import logging
import re
from typing import Any
from urllib.parse import quote

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph  # pyright: ignore[reportMissingTypeStubs]
from langgraph.runtime import Runtime

from app.common.evidence import CITE, EVIDENCE_CHARS, get_cited_ids, keep_known_cites
from app.common.llm import get_model
from app.common.messages import get_dialogue_history, message_text
from app.context.agent_context import AgentContext
from app.middleware.tool_step_events import emit_tool_step
from app.prompt.chat_prompt import ANSWER_SYSTEM, DISCLAIMER, DOCTOR_ANSWER_SYSTEM, NO_LOOKUP, REWRITE_SYSTEM, SMALL_TALK_SYSTEM
from app.state.chat_state import ChatState
from app.tools.hybrid_retrieval.pipeline import run_hybrid
from app.tools.skin_image.analysis import predict_skin_image_labels

logger = logging.getLogger(__name__)

BOOK_TOP = 4
HISTORY_MESSAGES = 8  # số tin gần nhất đưa vào model: đủ hiểu câu tiếp nối, không kéo cả hội thoại dài
CNN_TOP = 3
# `turn.build_human_message_content` gắn khối này vào tin có ảnh
IMAGE_MARKER = "\n\n[Ảnh đính kèm]"


def build_chat_graph() -> CompiledStateGraph[Any, AgentContext, Any, Any]:
    graph = StateGraph(ChatState, context_schema=AgentContext)
    graph.add_node("qa", answer_question)
    graph.add_edge(START, "qa")
    graph.add_edge("qa", END)
    # Bản RAM dùng cho test và lúc import; `main.py` thay bằng Postgres khi khởi động.
    return graph.compile(checkpointer=InMemorySaver())


# nuốt cả dấu phẩy giữa các mã đứng liền nhau, nếu không sẽ sót "vảy nến,."
CITE_RUN = re.compile(rf"[ \t]*{CITE.pattern}(?:[ \t]*,?[ \t]*{CITE.pattern})*")


# trả lời một lượt hỏi: phân tích ảnh, tra tài liệu rồi sinh câu trả lời
async def answer_question(state: ChatState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    history = get_dialogue_history(state["messages"])[-HISTORY_MESSAGES:]

    image_lines: list[str] = []
    top_labels: list[str] = []
    if ctx.image_keys:
        image_lines, top_labels = await analyze_images(ctx)
        await emit_tool_step(
            ctx, "Phân tích ảnh", {"images": len(ctx.image_keys)}, "\n".join(image_lines) or "không phân tích được ảnh"
        )

    query = await rewrite_query(history, ctx)
    # chào hỏi, cảm ơn: trả lời luôn, không tra sách nên không gắn nguồn và câu miễn trừ
    if query == NO_LOOKUP and not ctx.image_keys:
        reply = await stream_answer(SMALL_TALK_SYSTEM, history, ctx)
        return {"messages": [AIMessage(content=reply)]}
    # chỉ gửi ảnh không kèm chữ thì tra theo nhãn của CNN
    if not query or query == NO_LOOKUP:
        query = " ".join(top_labels)
    evidence: list[dict[str, Any]] = []
    if query:
        evidence = await search_book(query)
        found = "\n".join(f"[{item['id']}] {item['title']} {item['pages']}" for item in evidence)
        if evidence and ctx.audience != "doctor":
            found = f"tìm thấy {len(evidence)} đoạn liên quan"
        await emit_tool_step(ctx, "Tra cứu tài liệu", {"query": query}, found or "không tìm thấy đoạn nào")

    template = DOCTOR_ANSWER_SYSTEM if ctx.audience == "doctor" else ANSWER_SYSTEM
    system = template.replace("{context}", build_answer_context(evidence, image_lines))
    answer = await stream_answer(system, history, ctx)
    # nguồn chỉ dành cho bác sĩ; bệnh nhân thì gỡ cả mã [E#] phòng khi model vẫn viết
    if ctx.audience == "doctor":
        text = keep_known_cites(answer, {item["id"] for item in evidence})
        parts = (text, render_sources(text, evidence), DISCLAIMER)
    else:
        parts = (CITE_RUN.sub("", answer).strip(), DISCLAIMER)
    content = "\n\n".join(part for part in parts if part)
    return {"messages": [AIMessage(content=content)]}


async def stream_answer(system: str, history: list[AnyMessage], ctx: AgentContext) -> str:
    write = get_stream_writer()
    parts: list[str] = []
    async for chunk in get_model(ctx.model or None).astream([SystemMessage(content=system), *history]):
        if chunk.text:
            parts.append(chunk.text)
            write({"type": "token", "text": chunk.text})
    answer = "".join(parts).strip()
    if not answer:
        raise ValueError("model trả lời rỗng")
    return answer


async def rewrite_query(history: list[AnyMessage], ctx: AgentContext) -> str:
    """Câu tiếp nối ("bệnh đó có lây không?") phải thay đại từ thì tra sách mới trúng."""
    question = strip_image_block(message_text(history[-1]))
    if not question:
        return question
    transcript: list[str] = []
    for message in history[-HISTORY_MESSAGES:]:
        speaker = "Người dùng" if isinstance(message, HumanMessage) else "Trợ lý"
        transcript.append(f"{speaker}: {strip_image_block(message_text(message))[:500]}")
    try:
        reply = await get_model(ctx.model or None).ainvoke(
            [SystemMessage(content=REWRITE_SYSTEM), HumanMessage(content="\n".join(transcript))]
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("không viết lại được câu tra cứu, dùng nguyên câu hỏi: %s", exc)
        return question
    query = reply.text.strip()
    return NO_LOOKUP if NO_LOOKUP in query else query or question


async def analyze_images(ctx: AgentContext) -> tuple[list[str], list[str]]:
    """Dòng kết quả CNN cho prompt và nhãn CNN top-1 từng ảnh (dùng làm câu tra khi người dùng chỉ gửi ảnh)."""
    lines: list[str] = []
    top_labels: list[str] = []
    for index, key in enumerate(ctx.image_keys, 1):
        prediction = await predict_skin_image_labels(key, ctx.image_model or None)
        if prediction and prediction["top"]:
            top = prediction["top"][:CNN_TOP]
            labels = ", ".join(f"{item['disease']} {item['confidence']:.0%}" for item in top)
            lines.append(f"- Ảnh {index}, máy phân loại: {labels}")
            top_labels.append(top[0]["disease"])
    return lines, top_labels


async def search_book(query: str) -> list[dict[str, Any]]:
    candidates = await run_hybrid(query)
    evidence: list[dict[str, Any]] = []
    for number, candidate in enumerate(candidates[:BOOK_TOP], 1):
        evidence.append(
            {
                "id": f"E{number}",
                "title": candidate.get("title"),
                "section": candidate.get("section"),
                "pages": candidate.get("pages"),
                "text": candidate.get("text") or "",
                "document_id": candidate.get("document_id"),
                "chunk_id": candidate.get("chunk_id"),
                "page_start": candidate.get("page_start"),
                "page_end": candidate.get("page_end"),
            }
        )
    return evidence


def build_answer_context(evidence: list[dict[str, Any]], image_lines: list[str]) -> str:
    lines = ["## Đoạn tài liệu"]
    if not evidence:
        lines.append("- (không tìm thấy đoạn nào liên quan)")
    for item in evidence:
        lines.append(
            f"- [{item['id']}] {item['title']} {item['pages']} ({item['section']}): {item['text'][:EVIDENCE_CHARS]}"
        )
    if image_lines:
        lines.append("\n## Phân tích ảnh tự động (chỉ để tham khảo)")
        lines.extend(image_lines)
    return "\n".join(lines)


def render_sources(text: str, evidence: list[dict[str, Any]]) -> str:
    cited = get_cited_ids(text)
    lines: list[str] = []
    for item in evidence:
        if item["id"] in cited:
            label = f"{item['title']} {item['pages'] or ''}".rstrip()
            if item.get("document_id") and item.get("page_start"):
                # FE đọc link này để mở đúng đoạn OCR và trang PDF
                ref = [item["document_id"], item.get("chunk_id") or "", item["page_start"], item.get("page_end") or item["page_start"]]
                target = "/".join(quote(str(part), safe="") for part in ref)
                lines.append(f"- [{item['id']} · {label}](#cite/{target})")
            else:
                lines.append(f"- [{item['id']}] {label}")
    if not lines:
        return ""
    return "**Nguồn tham khảo**\n" + "\n".join(lines)


def strip_image_block(text: str) -> str:
    return text.split(IMAGE_MARKER, 1)[0].strip()


chat_graph = build_chat_graph()
