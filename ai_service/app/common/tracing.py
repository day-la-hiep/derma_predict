import logging
import time
from typing import Any
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.outputs import ChatGeneration, LLMResult

from app.common.step_recorder import StepRecorder
from app.config.settings import settings

logger = logging.getLogger("agent.trace")

_PREVIEW = 160
# Node nội bộ của `create_agent` ("model", "tools") và của chat graph; các chain con khác (RunnableSequence...) bị bỏ qua cho đỡ ồn.
_SKIP_NODES = {"__start__", "__end__"}
# Ngoại lệ điều khiển của LangGraph (huỷ, bubble-up), không phải lỗi.
_PAUSE_EXCEPTIONS = {"GraphInterrupt", "GraphBubbleUp", "NodeInterrupt"}


def shorten_for_log(value: Any) -> str:
    text = " ".join(str(value).split())
    if len(text) <= _PREVIEW:
        return text
    return text[: _PREVIEW - 1] + "…"


def get_model_name(serialized: dict[str, Any] | None, metadata: dict[str, Any] | None) -> str:
    if metadata and metadata.get("ls_model_name"):
        return str(metadata["ls_model_name"])
    return str((serialized or {}).get("name") or "llm")


class TraceCallback(AsyncCallbackHandler):
    # Phải chạy cùng task với graph để contextvar (`request_id`) còn nguyên trong dòng log.
    run_inline = True

    def __init__(self) -> None:
        self._starts: dict[UUID, float] = {}
        self._nodes: dict[UUID, str] = {}

    def _begin(self, run_id: UUID) -> None:
        self._starts[run_id] = time.perf_counter()

    def _elapsed(self, run_id: UUID) -> str:
        start = self._starts.pop(run_id, None)
        if start is None:
            return "?"
        return f"{time.perf_counter() - start:.2f}s"

    # ---- node của graph ----
    async def on_chain_start(self, serialized: dict[str, Any] | None, inputs: Any, *, run_id: UUID, name: str | None = None,
                             metadata: dict[str, Any] | None = None, parent_run_id: UUID | None = None, **kwargs: Any) -> None:
        node = (metadata or {}).get("langgraph_node")
        if not node or name != node or node in _SKIP_NODES:
            return
        # LangGraph bọc mỗi node thành 2 runnable lồng nhau cùng tên: chỉ ghi tầng ngoài, không thì mỗi node log đôi
        is_inner_wrapper = parent_run_id is not None and self._nodes.get(parent_run_id) == node
        if not is_inner_wrapper:
            self._begin(run_id)
            self._nodes[run_id] = node
            logger.info("NODE ▶ %s", node)

    async def on_chain_end(self, outputs: Any, *, run_id: UUID, **kwargs: Any) -> None:
        if run_id in self._starts:
            logger.info("NODE ◀ %s %s", self._nodes.pop(run_id, "?"), self._elapsed(run_id))

    async def on_chain_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        if run_id in self._starts:
            node, elapsed = self._nodes.pop(run_id, "?"), self._elapsed(run_id)
            if type(error).__name__ in _PAUSE_EXCEPTIONS:
                logger.info("NODE ⏸ %s tạm dừng chờ người dùng (%s)", node, elapsed)
            else:
                logger.error("NODE ✖ %s %s: %s (%s)", node, type(error).__name__, error, elapsed)

    # ---- LLM ----
    async def on_chat_model_start(self, serialized: dict[str, Any] | None, messages: list[list[Any]], *, run_id: UUID,
                                  metadata: dict[str, Any] | None = None, **kwargs: Any) -> None:
        self._begin(run_id)
        prompt = messages[0] if messages else []
        # Ước lượng (~4 ký tự/token) vì số token thật chỉ có sau khi provider trả lời; không tính schema tool.
        logger.info("LLM  ▶ %s (%d tin nhắn, ~%d token ngữ cảnh)", get_model_name(serialized, metadata), len(prompt),
                    count_tokens_approximately(prompt))

    async def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        generation = None
        if response.generations and response.generations[0]:
            generation = response.generations[0][0]
        message = generation.message if isinstance(generation, ChatGeneration) else None
        parts = [self._elapsed(run_id)]
        if isinstance(message, AIMessage):
            usage = message.usage_metadata
            if usage:
                parts.append(f"token in={usage.get('input_tokens', '?')} out={usage.get('output_tokens', '?')} "
                             f"total={usage.get('total_tokens', '?')}")
            if message.tool_calls:
                parts.append("tool_calls=" + ",".join(c["name"] for c in message.tool_calls))
            else:
                logger.debug("LLM  trả lời: %s", shorten_for_log(message.text))
        logger.info("LLM  ◀ %s", " | ".join(parts))

    async def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        logger.error("LLM  ✖ %s: %s (%s)", type(error).__name__, shorten_for_log(error), self._elapsed(run_id))

    # ---- tool ----
    async def on_tool_start(self, serialized: dict[str, Any] | None, input_str: str, *, run_id: UUID,
                            inputs: dict[str, Any] | None = None, **kwargs: Any) -> None:
        self._begin(run_id)
        name = (serialized or {}).get("name") or kwargs.get("name") or "tool"
        logger.info("TOOL ▶ %s %s", name, shorten_for_log(inputs if inputs is not None else input_str))

    async def on_tool_end(self, output: Any, *, run_id: UUID, **kwargs: Any) -> None:
        content = getattr(output, "content", output)
        logger.info("TOOL ◀ %s | %s", self._elapsed(run_id), shorten_for_log(content))

    async def on_tool_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        elapsed = self._elapsed(run_id)
        if type(error).__name__ in _PAUSE_EXCEPTIONS:
            logger.info("TOOL ⏸ chờ người dùng trả lời (%s)", elapsed)
        else:
            logger.warning("TOOL ✖ %s: %s (%s)", type(error).__name__, shorten_for_log(error), elapsed)


# Một instance dùng chung: trạng thái chỉ là bảng run_id -> thời điểm bắt đầu, mỗi run_id duy nhất.
trace_callback = TraceCallback()


def build_run_config(conversation_id: str) -> RunnableConfig:
    """`thread_id` = `conversation_id`"""
    callbacks: list[Any] = [trace_callback]
    if settings.AGENT_STEP_LOG_DIR:
        callbacks.append(StepRecorder(settings.AGENT_STEP_LOG_DIR, conversation_id))
    return {
        "configurable": {"thread_id": conversation_id},
        "callbacks": callbacks,
    }
