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
from app.tools.hybrid_retrieval.corpus import FINALIZE_REPORT_CORPUS
from app.tools.hybrid_retrieval.kg import ExtractedEntity
from app.tools.hybrid_retrieval.pipeline import run_hybrid

logger = logging.getLogger(__name__)

BOOK_TOP = 3
CASE_TOP = 2
LOG_TEXT = 300
BOOK_FIELDS = ("title", "section", "pages", "score", "text", "via_graph")


def _clip_log(value: Any) -> Any:
    # Log để đánh giá luồng: giữ đủ cấu trúc, cắt văn bản dài.
    if isinstance(value, str):
        return value if len(value) <= LOG_TEXT else value[:LOG_TEXT] + "…"
    if isinstance(value, list):
        return [_clip_log(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, dict):
        return {k: _clip_log(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    return value


async def call_logged(call_id: str, node: str, round_: int, tool: SourceName, purpose: str, args: dict[str, Any],
                      coro: Awaitable[Any]) -> tuple[Any, ToolLog]:
    start = time.perf_counter()
    try:
        result = await coro
        error = None
    except Exception as exc:  # noqa: BLE001
        logger.warning("%s: nguồn %s lỗi: %s", node, tool, exc)
        result, error = None, f"{type(exc).__name__}: {exc}"
    log = ToolLog(id=call_id, node=node, round=round_, tool=tool, purpose=purpose, input=args, output=_clip_log(_dump(result)), ms=int((time.perf_counter() - start) * 1000), error=error)
    return result, log


def _dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_dump(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def _fixed_entities(entities: list[ExtractedEntity]):
    # Thực thể do intake / reflect trích sẵn: pipeline không gọi thêm LLM để mở rộng BM25.
    async def get(_: str) -> list[ExtractedEntity]:
        return entities
    return get


async def search_book(query: str, entities: list[ExtractedEntity]) -> dict[str, Any]:
    result = await run_hybrid(query, entities_fn=_fixed_entities(entities))
    # Chunk từ nhánh graph có thể chỉ có `_id`: gộp về một khoá `chunk_id` để label khử trùng.
    chunks = [{"chunk_id": c.get("chunk_id") or c.get("_id"), **{k: c.get(k) for k in BOOK_FIELDS}} for c in result.ranked[:BOOK_TOP]]
    return {"bm25_query": result.bm25_query, "ranked_by": "reranker" if result.reranked else "rrf", "notes": result.notes, "chunks": chunks}


async def search_cases(query: str, entities: list[ExtractedEntity]) -> dict[str, Any]:
    result = await run_hybrid(query, corpus=FINALIZE_REPORT_CORPUS, entities_fn=_fixed_entities(entities))
    # Chỉ giữ phần lâm sàng đã ẩn danh; ảnh không đưa vào luồng suy luận.
    cases = [{k: v for k, v in c.items() if k not in ("images", "patient_info") and not k.startswith("_")} for c in result.ranked[:CASE_TOP]]
    return {"ranked_by": "reranker" if result.reranked else "rrf", "notes": result.notes, "cases": cases}


async def expand_diseases(disease_ids: list[str]) -> list[Any]:
    return await get_knowledge_client().expand_core_diseases(ExpandDiseasesInput(disease_ids=disease_ids[:5]))


async def get_patient_context(ctx: AgentContext) -> dict[str, Any]:
    # Fact của chính lượt này phải vào graph theo dõi trước thì mới mở rộng được từ chúng.
    await save_turn_facts(ctx)
    return await get_knowledge_client().get_patient_facts(ctx.patient_profile_id)
