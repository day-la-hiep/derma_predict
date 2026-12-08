import asyncio
import logging
from typing import Any, cast

from langchain_core.messages import AIMessage, HumanMessage
from derma_shared.constants import CONVERSATION_EVENTS_STREAM, STREAM_DONE_SENTINEL

from app.dto.turn_request import TurnRequest
from app.common.tracing import build_run_config
from app.graph.chat_graph import chat_graph
from app.middleware.tool_step_events import emit
from app.context.agent_context import AgentContext
from app.context.turn_context_builder import build_context
from app.deps import get_conversation_client, get_redis_client

logger = logging.getLogger(__name__)

_ERROR_TEXT = (
    "Xin lỗi, hệ thống gặp sự cố khi xử lý câu hỏi này (có thể do quá tải "
    "tạm thời). Vui lòng thử lại sau ít phút."
)


def build_human_message_content(req: TurnRequest) -> str:
    """Ghi tên ảnh đính kèm vào tin để lượt sau model vẫn biết người dùng từng gửi ảnh."""
    content = req.content or ""
    image_lines: list[str] = []
    for attachment in req.attached_files or []:
        if attachment.content_type.startswith("image/"):
            image_lines.append(f"- {attachment.file_name}")
    if not image_lines:
        return content
    return content + "\n\n[Ảnh đính kèm]\n" + "\n".join(image_lines)


async def stream_chat_graph(
    input_: object,
    base: dict[str, Any],
    context: AgentContext,
    req: TurnRequest,
    streamed_text: list[str],
) -> AIMessage | None:
    """Chạy chat graph, forward token; trả AIMessage cuối của lượt."""
    final_message: AIMessage | None = None

    async for mode, chunk in chat_graph.astream(  # pyright: ignore[reportUnknownMemberType]
        input_,
        config=build_run_config(req.conversation_id),
        context=context,
        stream_mode=["updates", "custom"],
    ):
        if mode == "custom":
            # token câu trả lời do node `qa` phát qua stream writer (`graph/chat_graph.py::answer_question`)
            payload = cast("dict[str, Any]", chunk)
            if payload.get("type") == "token" and payload.get("text"):
                streamed_text.append(payload["text"])
                await emit(
                    req.conversation_id,
                    {"type": "message.delta", "delta": payload["text"], **base},
                )
            continue

        # mode == "updates": câu trả lời hoàn chỉnh (đã thêm nguồn và câu miễn trừ) nằm trong update của node `qa`
        node_update = cast(dict[str, Any], chunk).get("qa")
        if node_update and node_update.get("messages"):
            last = node_update["messages"][-1]
            if isinstance(last, AIMessage):
                final_message = last

    return final_message


async def handle_turn(req: TurnRequest) -> None:
    input_ = {"messages": [HumanMessage(content=build_human_message_content(req), id=req.user_message_id)]}
    context = await build_context(req)
    base: dict[str, Any] = {
        "conversation_id": req.conversation_id,
        "message_id": req.message_id,
    }

    await emit(
        req.conversation_id, {"type": "message.started", "corr_id": req.corr_id, **base}
    )

    streamed_text: list[str] = []
    try:
        final_message = await stream_chat_graph(input_, base, context, req, streamed_text)
        answer = final_message.text if final_message is not None else ""
    except asyncio.CancelledError:
        # người dùng bấm Dừng: giữ phần đã stream; nuốt CancelledError vì turn phải đóng bình thường (xoá active key, ack)
        logger.info("turn %s bị người dùng dừng", req.message_id)
        answer = "".join(streamed_text)
    except Exception as exc:  # noqa: BLE001
        # Không để lỗi lọt ra ngoài (turn sẽ treo, message kẹt "queued"); coi như "done" với nội dung báo lỗi
        # vì thêm status "error" phải sửa cả DTO/FE/DB enum.
        logger.exception("lỗi khi chạy turn %s: %s", req.message_id, exc)
        answer = _ERROR_TEXT

    await finish_turn(
        req,
        {"type": "message.done", "content": answer, **base},
        content=answer,
        reasoning=context.reasoning_steps,
    )


async def finish_turn(
    req: TurnRequest,
    event: dict[str, Any],
    *,
    content: str,
    reasoning: list[dict[str, Any]] | None = None,
) -> None:
    """Lưu kết quả trước khi phát done để FE không mở lượt mới khi conversation vẫn giữ tin queued."""
    result = {
        "conversation_id": req.conversation_id,
        "content": content,
        "status": "done",
        "reasoning": reasoning or None,
    }
    try:
        await get_conversation_client().post_turn_result(req.message_id, result)
    except Exception:  # noqa: BLE001
        # tin assistant ở conversation vẫn `queued` tới khi quá hạn; FE đã nhận câu trả lời qua stream
        logger.error("Không gửi được kết quả turn %s về conversation", req.message_id, exc_info=True)
    await emit(req.conversation_id, event)
    await get_redis_client().add_stream_event(
        CONVERSATION_EVENTS_STREAM.format(conversation_id=req.conversation_id), STREAM_DONE_SENTINEL
    )

