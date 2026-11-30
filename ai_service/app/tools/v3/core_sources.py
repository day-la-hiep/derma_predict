import logging
import time
from collections.abc import Awaitable
from typing import Any

from derma_shared.core_prediction import ExpandDiseasesInput
from pydantic import BaseModel

from app.context.agent_context import AgentContext
from app.deps import get_knowledge_client
from app.reasoning.patient_fact_store import save_turn_facts
from app.state.v3.evidence_pool import SourceName, ToolLog
from app.tools.hybrid_retrieval.kg import ExtractedEntity
from app.tools.hybrid_retrieval.pipeline import run_hybrid

logger = logging.getLogger(__name__)

BOOK_TOP = 3
LOG_TEXT = 300
BOOK_FIELDS = ("title", "section", "pages", "score", "text", "via_graph")


def clip_log_value(value: Any) -> Any:
    # Log để đánh giá luồng: giữ đủ cấu trúc, cắt văn bản dài.
    if isinstance(value, str):
        if len(value) <= LOG_TEXT:
            return value
        return value[:LOG_TEXT] + "…"
    if isinstance(value, list):
        return [clip_log_value(item) for item in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, dict):
        return {key: clip_log_value(item) for key, item in value.items()}  # pyright: ignore[reportUnknownVariableType]
    return value


async def call_logged(call_id: str, node: str, round_: int, tool: SourceName, purpose: str, args: dict[str, Any],
                      coro: Awaitable[Any]) -> tuple[Any, ToolLog]:
    started_at = time.perf_counter()
    result = None
    error = None
    try:
        result = await coro
    except Exception as exc:  # noqa: BLE001
        logger.warning("%s: nguồn %s lỗi: %s", node, tool, exc)
        error = f"{type(exc).__name__}: {exc}"
    elapsed_ms = int((time.perf_counter() - started_at) * 1000)
    log = ToolLog(id=call_id, node=node, round=round_, tool=tool, purpose=purpose, input=args,
                  output=clip_log_value(dump_result(result)), ms=elapsed_ms, error=error)
    return result, log


def dump_result(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [dump_result(item) for item in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def use_fixed_entities(entities: list[ExtractedEntity]):
    # Thực thể do intake / reflect trích sẵn: pipeline không gọi thêm LLM để mở rộng BM25.
    async def get_entities(_: str) -> list[ExtractedEntity]:
        return entities
    return get_entities


async def search_book(query: str, entities: list[ExtractedEntity]) -> dict[str, Any]:
    result = await run_hybrid(query, entities_fn=use_fixed_entities(entities))
    # Chunk từ nhánh graph có thể chỉ có `_id`: gộp về một khoá `chunk_id` để label khử trùng.
    chunks: list[dict[str, Any]] = []
    for candidate in result.ranked[:BOOK_TOP]:
        chunk = {"chunk_id": candidate.get("chunk_id") or candidate.get("_id")}
        for field in BOOK_FIELDS:
            chunk[field] = candidate.get(field)
        chunks.append(chunk)
    ranked_by = "reranker" if result.reranked else "rrf"
    return {"bm25_query": result.bm25_query, "ranked_by": ranked_by, "notes": result.notes, "chunks": chunks}


async def expand_diseases(disease_ids: list[str]) -> list[Any]:
    return await get_knowledge_client().expand_core_diseases(ExpandDiseasesInput(disease_ids=disease_ids[:5]))


async def get_patient_context(ctx: AgentContext) -> dict[str, Any]:
    # Fact của chính lượt này phải vào graph theo dõi trước thì mới mở rộng được từ chúng.
    await save_turn_facts(ctx)
    return await get_knowledge_client().get_patient_facts(ctx.patient_profile_id)
