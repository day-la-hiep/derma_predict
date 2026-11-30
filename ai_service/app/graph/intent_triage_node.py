import logging
from typing import Any, Literal

from langchain.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from app.common.messages import message_text
from app.common.llm import get_model
from app.prompt.intent_triage_prompt import TRIAGE_SYSTEM
from app.state.chat_state import ChatState
from app.context.agent_context import AgentContext
from app.config.settings import settings

logger = logging.getLogger(__name__)

_CONTEXT_MESSAGES = 6  # số tin gần nhất đưa vào để hiểu ngữ cảnh ("vâng", "3 ngày" là tiếp nối câu hỏi y khoa)
_CONTEXT_CHARS = 300


class TriageDecision(BaseModel):
    route: Literal["answer", "diagnose"]
    reply: str = Field(
        default="",
        description="Câu trả lời ngắn khi route=answer; để trống khi route=diagnose",
    )


def build_recent_transcript(messages: list[AnyMessage]) -> str:
    """Vài tin gần nhất dạng văn bản (bỏ tin tool và tin AI không có chữ), tin cuối là tin cần phân loại."""
    lines: list[str] = []
    for message in messages:
        if not isinstance(message, (HumanMessage, AIMessage)):
            continue
        text = message_text(message).strip()
        if not text:
            continue
        speaker = "Người dùng" if isinstance(message, HumanMessage) else "Trợ lý"
        lines.append(f"{speaker}: {text[:_CONTEXT_CHARS]}")
    return "\n".join(lines[-_CONTEXT_MESSAGES:])


async def classify_message_intent(messages: list[AnyMessage], model: str) -> TriageDecision:
    structured = get_model(model or None).with_structured_output(
        TriageDecision, method="function_calling"
    )
    result = await structured.ainvoke(
        [
            SystemMessage(content=TRIAGE_SYSTEM),
            HumanMessage(content=build_recent_transcript(messages)),
        ]
    )
    assert isinstance(result, TriageDecision)
    return result

# `turn.build_human_message_content` gắn dòng này vào tin có ảnh: ảnh luôn cần graph tiền chẩn đoán, khỏi tốn một lần gọi LLM
_IMAGE_MARKER = "[Ảnh đính kèm]"


async def triage(
    state: ChatState, runtime: Runtime[AgentContext]
) -> dict[str, Any]:
    messages = state["messages"]
    last = messages[-1] if messages else None
    if not isinstance(last, HumanMessage) or _IMAGE_MARKER in message_text(last):
        return {"route": "diagnose"}
    try:
        decision = await classify_message_intent(
            messages, settings.AGENT_TRIAGE_MODEL or runtime.context.model
        )
    except Exception as exc:  # noqa: BLE001 — triage hỏng không được chặn câu hỏi y khoa
        logger.warning("lỗi, chuyển sang graph tiền chẩn đoán: %s", exc)
        return {"route": "diagnose"}
    if decision.route != "answer" or not decision.reply.strip():
        return {"route": "diagnose"}
    return {
        "route": "answer",
        "messages": [AIMessage(content=decision.reply.strip())],
    }
