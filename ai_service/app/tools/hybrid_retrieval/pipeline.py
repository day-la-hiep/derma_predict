import asyncio
import logging
from typing import Any, TypeVar

import httpx

from app.tools.hybrid_retrieval.fusion import book_result, merge_by_id
from app.tools.hybrid_retrieval.kg import ExtractedEntity, extract_entities
from app.config.settings import settings
from app.deps import get_knowledge_client

T = TypeVar("T")

logger = logging.getLogger(__name__)

LEG_LIMIT = 20  # số chunk lấy về từ mỗi nhánh (semantic / BM25) trước khi trộn / rerank
POOL = 20  # số chunk giữ lại sau RRF để đem rerank
PASSAGE_CHARS = 3000  # cắt đoạn đưa vào reranker (giới hạn kích thước request / chi phí token)

Payloads = list[dict[str, Any]]


async def rerank_candidates(query: str, candidates: Payloads) -> Payloads | None:
    """Chấm điểm qua OpenRouter và xếp lại ứng viên, hoặc trả None để giữ thứ tự RRF."""
    if not settings.RERANKER_MODEL:
        return None  # tắt rerank: giữ thứ tự RRF
    passages = [candidate["_passage"] for candidate in candidates]
    # reranker trả 400 cho cả lô nếu query hoặc một đoạn rỗng: chỉ gửi đoạn có chữ, đoạn rỗng giữ điểm 0
    kept = [index for index, passage in enumerate(passages) if passage.strip()]
    if not query.strip() or not kept:
        logger.warning("bỏ rerank: query hoặc mọi đoạn đều rỗng")
        return None
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{settings.OPENROUTER_BASE_URL}/rerank",
                headers={"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"},
                json={"model": settings.RERANKER_MODEL, "query": query, "documents": [passages[index] for index in kept]},
            )
            resp.raise_for_status()
        scores = [0.0] * len(passages)
        for item in resp.json()["results"]:
            scores[kept[item["index"]]] = float(item["relevance_score"])
    except Exception as exc:  # noqa: BLE001  # mất mạng, hết quota, model không có trên OpenRouter...
        logger.warning("không dùng được %s: %s", settings.RERANKER_MODEL, exc)
        return None

    # làm tròn TRƯỚC khi sắp xếp: điểm sát nhau thành hoà và giữ thứ tự cũ (RRF / nhánh)
    scored: list[dict[str, Any]] = []
    for candidate, score in zip(candidates, scores, strict=True):
        scored.append({**candidate, "score": round(score, 3)})
    return sorted(scored, key=lambda candidate: candidate["score"], reverse=True)


async def graph_search(entities: list[ExtractedEntity], limit: int) -> Payloads:
    """Chunk sách chứa đoạn trích đã duyệt trên cạnh graph business của thực thể; rỗng khi không có thực thể y khoa."""
    names: list[str] = []
    for entity in entities:
        if entity.type == "other":
            continue
        for name in (entity.text, entity.vi):
            if name:
                names.append(name)
    if not names:
        return []
    return await get_knowledge_client().search_by_graph(names, limit)


def expand_query(query: str, entities: list[ExtractedEntity]) -> str:
    """BM25 chỉ khớp đúng chữ: thêm tên Anh + Việt của thực thể để bắt cả sách viết khác ngôn ngữ với câu hỏi."""
    covered_text = query.lower()
    extra_terms: list[str] = []
    for entity in entities:
        for term in (entity.text, entity.vi):
            if term and term.lower() not in covered_text:
                covered_text += " " + term.lower()
                extra_terms.append(term)
    return " ".join([query, *extra_terms])


def to_candidates(payloads: Payloads) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for payload in payloads:
        passage = str(payload.get("context_text") or payload.get("text", ""))[:PASSAGE_CHARS]
        candidates.append({**book_result(payload), "_passage": passage})
    return candidates


def unwrap_leg_result(name: str, result: list[T] | BaseException) -> list[T]:
    """Nhánh lỗi -> rỗng và ghi log, để các nhánh còn lại vẫn cho kết quả."""
    if isinstance(result, BaseException):
        logger.error("[hybrid] nhánh %s lỗi: %s: %s", name, type(result).__name__, result, exc_info=result)
        return []
    return result


async def run_hybrid(query: str) -> Payloads:
    knowledge = get_knowledge_client()
    # trích thực thể một lần để mở rộng query BM25 (Việt–Anh)
    try:
        entities = await extract_entities(query)
    except Exception as exc:  # noqa: BLE001
        logger.error("[hybrid] không trích được thực thể để mở rộng query: %s", exc, exc_info=True)
        entities = []
    bm25_query = expand_query(query, entities)
    semantic_result, bm25_result, graph_result = await asyncio.gather(
        knowledge.search_semantic(query, LEG_LIMIT), knowledge.search_bm25(bm25_query, LEG_LIMIT), graph_search(entities, LEG_LIMIT), return_exceptions=True
    )
    semantic = unwrap_leg_result("semantic", semantic_result)
    bm25 = unwrap_leg_result("bm25", bm25_result)
    graph = unwrap_leg_result("graph", graph_result)

    # trộn các nhánh theo RRF, khử trùng theo id của nguồn
    candidates = to_candidates(merge_by_id(semantic, bm25, graph, POOL))
    reranked = await rerank_candidates(query, candidates) if candidates else None
    return reranked if reranked is not None else candidates
