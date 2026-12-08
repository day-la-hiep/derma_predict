import logging
import re
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph  # pyright: ignore[reportMissingTypeStubs]
from langgraph.runtime import Runtime

from app.common.llm import get_model
from app.common.messages import get_dialogue_history, message_text
from app.config.settings import settings
from app.context.agent_context import AgentContext
from app.deps import get_attachment_store
from app.middleware.tool_step_events import emit_tool_step
from app.prompt.qa_prompt import ANSWER_SYSTEM, DISCLAIMER, REWRITE_SYSTEM
from app.state.chat_state import ChatState
from app.tools.hybrid_retrieval.pipeline import run_hybrid
from app.tools.skin_image.analysis import predict_skin_image_labels
from app.tools.skin_image.vision import VisionError, describe_skin_image

logger = logging.getLogger(__name__)

BOOK_TOP = 4
HISTORY_MESSAGES = 8  # số tin gần nhất đưa vào model: đủ hiểu câu tiếp nối, không kéo cả hội thoại dài
CNN_TOP = 3
EVIDENCE_CHARS = 1200
# `turn.build_human_message_content` gắn khối này vào tin có ảnh
IMAGE_MARKER = "\n\n[Ảnh đính kèm]"
# Model dẫn nguồn dạng [E1] hoặc [E1, E2].
CITE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")


def strip_image_block(text: str) -> str:
    return text.split(IMAGE_MARKER, 1)[0].strip()


async def rewrite_query(history: list[AnyMessage], ctx: AgentContext) -> str:
    """Câu tiếp nối ("bệnh đó có lây không?") phải thay đại từ thì tra sách mới trúng."""
    question = strip_image_block(message_text(history[-1]))
    if len(history) == 1 or not question:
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
    return reply.text.strip() or question


async def analyze_images(ctx: AgentContext) -> tuple[list[str], list[str]]:
    """Dòng mô tả ảnh cho prompt và nhãn CNN top-1 từng ảnh (dùng làm câu tra khi người dùng chỉ gửi ảnh)."""
    lines: list[str] = []
    top_labels: list[str] = []
    for index, key in enumerate(ctx.image_keys, 1):
        prediction = await predict_skin_image_labels(key, ctx.image_model or None)
        if prediction and prediction["top"]:
            top = prediction["top"][:CNN_TOP]
            labels = ", ".join(f"{item['disease']} {item['confidence']:.0%}" for item in top)
            lines.append(f"- Ảnh {index}, máy phân loại: {labels}")
            top_labels.append(top[0]["disease"])
        if not settings.AGENT_VISION_MODEL:
            continue
        image_bytes = await get_attachment_store().get_object_bytes(key)
        if image_bytes is None:
            logger.warning("không tải được ảnh %s để mô tả", key)
            continue
        try:
            description = await describe_skin_image(image_bytes)
        except VisionError as exc:
            logger.warning("không mô tả được ảnh %s: %s", key, exc)
            continue
        lines.append(f"- Ảnh {index}, mô tả: {description}")
    return lines, top_labels


async def search_book(query: str) -> list[dict[str, Any]]:
    candidates = await run_hybrid(query)
    evidence: list[dict[str, Any]] = []
    for number, candidate in enumerate(candidates[:BOOK_TOP], 1):
        evidence.append({
            "id": f"E{number}",
            "title": candidate.get("title"),
            "section": candidate.get("section"),
            "pages": candidate.get("pages"),
            "text": candidate.get("text") or "",
        })
    return evidence


def build_answer_context(evidence: list[dict[str, Any]], image_lines: list[str]) -> str:
    lines = ["## Đoạn tài liệu"]
    if not evidence:
        lines.append("- (không tìm thấy đoạn nào liên quan)")
    for item in evidence:
        lines.append(f"- [{item['id']}] {item['title']} {item['pages']} ({item['section']}): {item['text'][:EVIDENCE_CHARS]}")
    if image_lines:
        lines.append("\n## Phân tích ảnh tự động (chỉ để tham khảo)")
        lines.extend(image_lines)
    return "\n".join(lines)


def keep_known_cites(text: str, ids: set[str]) -> str:
    def keep_known(match: re.Match[str]) -> str:
        known = [evidence_id.strip() for evidence_id in match.group(1).split(",") if evidence_id.strip() in ids]
        return f"[{', '.join(known)}]" if known else ""

    return CITE.sub(keep_known, text).strip()


def render_sources(text: str, evidence: list[dict[str, Any]]) -> str:
    cited = {evidence_id.strip() for match in CITE.finditer(text) for evidence_id in match.group(1).split(",")}
    lines: list[str] = []
    for item in evidence:
        if item["id"] in cited:
            lines.append(f"- [{item['id']}] {item['title']} {item['pages'] or ''}".rstrip())
    if not lines:
        return ""
    return "**Nguồn tham khảo**\n" + "\n".join(lines)


async def answer_question(state: ChatState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    history = get_dialogue_history(state["messages"])[-HISTORY_MESSAGES:]

    image_lines: list[str] = []
    top_labels: list[str] = []
    if ctx.image_keys:
        image_lines, top_labels = await analyze_images(ctx)
        await emit_tool_step(ctx, "Phân tích ảnh", {"images": len(ctx.image_keys)}, "\n".join(image_lines) or "không phân tích được ảnh")

    # chỉ gửi ảnh, không viết gì: tra theo nhãn máy đoán để vẫn có tài liệu tham khảo
    query = await rewrite_query(history, ctx) or " ".join(top_labels)
    evidence: list[dict[str, Any]] = []
    if query:
        evidence = await search_book(query)
        found = "\n".join(f"[{item['id']}] {item['title']} {item['pages']}" for item in evidence)
        await emit_tool_step(ctx, "Tra cứu tài liệu", {"query": query}, found or "không tìm thấy đoạn nào")

    system = ANSWER_SYSTEM.replace("{context}", build_answer_context(evidence, image_lines))
    write = get_stream_writer()
    parts: list[str] = []
    async for chunk in get_model(ctx.model or None).astream([SystemMessage(content=system), *history]):
        if chunk.text:
            parts.append(chunk.text)
            write({"type": "token", "text": chunk.text})
    text = keep_known_cites("".join(parts), {item["id"] for item in evidence})
    if not text:
        raise ValueError("model trả lời rỗng")
    # nguồn và câu miễn trừ do code thêm để luôn có, không phụ thuộc model
    content = "\n\n".join(part for part in (text, render_sources(text, evidence), DISCLAIMER) if part)
    return {"messages": [AIMessage(content=content)]}


def build_chat_graph(checkpointer: BaseCheckpointSaver[str] | None = None) -> CompiledStateGraph[Any, AgentContext, Any, Any]:
    graph = StateGraph(ChatState, context_schema=AgentContext)
    graph.add_node("qa", answer_question)
    graph.add_edge(START, "qa")
    graph.add_edge("qa", END)
    # Bản RAM dùng cho test/debug và lúc import; `main.py` thay bằng Postgres khi khởi động.
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


chat_graph = build_chat_graph()
