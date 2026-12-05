import json
from typing import Any

from derma_shared.constants import CONVERSATION_EVENTS_STREAM

from app.context.agent_context import AgentContext
from app.deps import get_redis_client

async def emit(conversation_id: str, payload: dict[str, Any]) -> None:
    """Ghi event vào Redis Stream của hội thoại; consultation đọc ra SSE cho FE."""
    await get_redis_client().add_stream_event(
        CONVERSATION_EVENTS_STREAM.format(conversation_id=conversation_id), json.dumps(payload, ensure_ascii=False, default=str)
    )

def next_step_label(ctx: AgentContext, display_name: str) -> tuple[str, str]:
    call_number = ctx.tool_counts.get(display_name, 0) + 1
    ctx.tool_counts[display_name] = call_number
    # lần 1 giữ id/nhãn cũ để dữ liệu đã lưu và FE hiện tại vẫn khớp
    if call_number == 1:
        return f"{ctx.message_id}-tool-{display_name}", display_name
    return f"{ctx.message_id}-tool-{display_name}-{call_number}", f"{display_name} (lần {call_number})"


async def emit_tool_step(
    ctx: AgentContext, tool_name: str, tool_args: Any, content: Any
) -> None:
    """Ghi bước tool vào `ctx.reasoning_steps` và phát `message.tool_result`; """
    step_id, label = next_step_label(ctx, tool_name)
    step = {
        "id": step_id,
        "title": f"Gọi tool: {label}",
        "input": tool_args,
        "content": str(content),
        "status": "done",
        "type": "tool",
    }
    ctx.reasoning_steps.append(step)

    # Không có conversation_id (chạy trực tiếp để debug) thì chỉ ghi bước, không publish.
    if not ctx.conversation_id:
        return
    await emit(
        ctx.conversation_id,
        {
            "type": "message.tool_result",
            "step_id": step_id,
            "tool": label,
            "input": tool_args,
            "content": content,
            "conversation_id": ctx.conversation_id,
            "message_id": ctx.message_id,
        },
    )
