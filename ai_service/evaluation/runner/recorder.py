import time
from typing import Any
from uuid import UUID

from langchain_core.outputs import LLMResult

from app.common.tracing import TraceCallback


class RunRecorder(TraceCallback):
    """Giữ log NODE ▶/◀ như khi chạy thật, đồng thời ghi thời gian từng node và số lần gọi LLM vào trace (T12)."""

    def __init__(self) -> None:
        super().__init__()
        self.nodes: list[dict[str, Any]] = []
        self.llm_calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.llm_errors = 0

    def reset(self) -> None:
        self.nodes, self.llm_calls, self.tokens_in, self.tokens_out, self.llm_errors = [], 0, 0, 0, 0

    async def on_chain_end(self, outputs: Any, *, run_id: UUID, **kwargs: Any) -> None:
        if run_id in self._starts:
            self.nodes.append({"node": self._nodes.get(run_id, "?"), "seconds": round(time.perf_counter() - self._starts[run_id], 3)})
        await super().on_chain_end(outputs, run_id=run_id, **kwargs)

    async def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        # gọi lớp cha để giữ dòng log "LLM ◀ <giây> token ..." (bản đầu quên, log mất thời gian từng lần gọi LLM)
        await super().on_llm_end(response, **kwargs)
        self.llm_calls += 1
        for gens in response.generations:
            for gen in gens:
                usage = getattr(getattr(gen, "message", None), "usage_metadata", None) or {}
                self.tokens_in += int(usage.get("input_tokens", 0))
                self.tokens_out += int(usage.get("output_tokens", 0))

    async def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        # graph nuốt lỗi LLM rồi chạy tiếp (ranking rỗng, status vẫn done): đếm để run hỏng lộ ra ở T12
        await super().on_llm_error(error, **kwargs)
        self.llm_errors += 1

    def snapshot(self) -> dict[str, Any]:
        return {"nodes": self.nodes, "llm_calls": self.llm_calls, "llm_errors": self.llm_errors, "tokens_in": self.tokens_in, "tokens_out": self.tokens_out}
