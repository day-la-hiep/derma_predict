import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx

from app.tools.hybrid_retrieval.corpus import DOCUMENT_CORPUS, Corpus
from app.tools.hybrid_retrieval.fusion import merge_by_id
from app.tools.hybrid_retrieval.kg import ExtractedEntity, extract_entities
from app.config.settings import settings
from app.deps import get_knowledge_client

T = TypeVar("T")

logger = logging.getLogger(__name__)

LEG_LIMIT = 20  # số chunk lấy về từ mỗi nhánh (semantic / BM25) trước khi trộn / rerank
POOL = 20  # số chunk giữ lại sau RRF để đem rerank
PASSAGE_CHARS = 3000  # cắt đoạn đưa vào reranker (giới hạn kích thước request / chi phí token)

Payloads = list[dict[str, Any]]


@dataclass
class HybridResult:
    bm25_query: str
    notes: list[str] = field(default_factory=lambda: list[str]())
    semantic: Payloads = field(default_factory=lambda: Payloads())
    bm25: Payloads = field(default_factory=lambda: Payloads())
    graph: Payloads = field(default_factory=lambda: Payloads())  # chunk chứa đoạn trích graph business của thực thể; rỗng khi nhánh tắt
    candidates: list[dict[str, Any]] = field(default_factory=lambda: list[dict[str, Any]]())  # sau RRF, chưa rerank
    ranked: list[dict[str, Any]] = field(default_factory=lambda: list[dict[str, Any]]())  # sau rerank, hoặc thứ tự RRF nếu không rerank được
    reranked: bool = False


async def rerank(query: str, passages: list[str]) -> list[float] | None:
    """Điểm liên quan 0..1 (Qwen3-Reranker qua OpenRouter) cho từng đoạn, cùng thứ tự `passages`; `None` nếu reranker không dùng được."""
    if not passages:
        return []
    if not settings.RERANKER_MODEL:
        return None  # tắt rerank: giữ thứ tự RRF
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
        return scores
    except Exception as exc:  # noqa: BLE001  # mất mạng, hết quota, model không có trên OpenRouter...
        logger.warning("không dùng được %s: %s", settings.RERANKER_MODEL, exc)
        return None


async def graph_search(entities: list[ExtractedEntity], limit: int, corpus: Corpus = DOCUMENT_CORPUS) -> Payloads:
    """Chunk sách chứa đoạn trích đã duyệt trên cạnh graph business của thực thể; rỗng khi không phải corpus sách hoặc không có thực thể y khoa."""
    names: list[str] = []
    for entity in entities:
        if entity.type == "other":
            continue
        for name in (entity.text, entity.vi):
            if name:
                names.append(name)
    if corpus.name != DOCUMENT_CORPUS.name or not names:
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


def to_candidates(payloads: Payloads, corpus: Corpus = DOCUMENT_CORPUS) -> list[dict[str, Any]]:
    # khoá bắt đầu bằng "_" bị `_clean` của tool loại khỏi kết quả trả cho agent
    candidates: list[dict[str, Any]] = []
    for payload in payloads:
        passage = str(payload.get("context_text") or payload.get("text", ""))[:PASSAGE_CHARS]
        candidates.append({**corpus.to_result(payload), "_id": str(payload.get(corpus.id_key) or ""), "_passage": passage})
    return candidates


async def rank_candidates(
    query: str, candidates: list[dict[str, Any]], rerank_fn: Callable[[str, list[str]], Awaitable[list[float] | None]] | None = None
) -> list[dict[str, Any]] | None:
    """Xếp theo điểm rerank; `None` nếu reranker không dùng được."""
    rerank_fn = rerank_fn or rerank
    scores = await rerank_fn(query, [candidate["_passage"] for candidate in candidates])
    if scores is None:
        return None
    # làm tròn TRƯỚC khi sắp xếp: điểm sát nhau thành hoà và giữ thứ tự cũ (RRF / nhánh)
    scored: list[dict[str, Any]] = []
    for candidate, score in zip(candidates, scores, strict=True):
        scored.append({**candidate, "score": round(score, 3)})
    return sorted(scored, key=lambda candidate: candidate["score"], reverse=True)


def unwrap_leg_result(name: str, result: list[T] | BaseException, notes: list[str]) -> list[T]:
    """Nhánh lỗi -> rỗng + ghi chú, để các nhánh còn lại vẫn cho kết quả."""
    if isinstance(result, BaseException):
        logger.error("[hybrid] nhánh %s lỗi: %s: %s", name, type(result).__name__, result, exc_info=result)
        notes.append(f"Nhánh {name} không dùng được: {type(result).__name__}: {result}")
        return []
    return result


async def run_hybrid(
    query: str,
    *,
    corpus: Corpus = DOCUMENT_CORPUS,
    semantic_fn: Callable[[str, int], Awaitable[Payloads]] | None = None,
    bm25_fn: Callable[[str, int], Awaitable[Payloads]] | None = None,
    entities_fn: Callable[[str], Awaitable[list[ExtractedEntity]]] | None = None,
    graph_fn: Callable[[list[ExtractedEntity], int], Awaitable[Payloads]] | None = None,
    rerank_fn: Callable[[str, list[str]], Awaitable[list[float] | None]] | None = None,
) -> HybridResult:
    notes: list[str] = []
    semantic_fn = semantic_fn or (lambda q, n: get_knowledge_client().search_semantic(q, n, corpus=corpus.name))
    bm25_fn = bm25_fn or (lambda q, n: get_knowledge_client().search_bm25(q, n, corpus=corpus.name))
    graph_fn = graph_fn or (lambda e, n: graph_search(e, n, corpus))
    # trích thực thể một lần để mở rộng query BM25 (Việt–Anh)
    try:
        entities = await (entities_fn or extract_entities)(query)
    except Exception as exc:  # noqa: BLE001
        logger.error("[hybrid] không trích được thực thể để mở rộng query: %s", exc, exc_info=True)
        entities = []
        notes.append(f"Không mở rộng được query Việt–Anh ({type(exc).__name__}) — BM25 dùng query gốc.")
    bm25_query = expand_query(query, entities)
    semantic_result, bm25_result, graph_result = await asyncio.gather(
        semantic_fn(query, LEG_LIMIT), bm25_fn(bm25_query, LEG_LIMIT), graph_fn(entities, LEG_LIMIT), return_exceptions=True
    )
    semantic = unwrap_leg_result("semantic", semantic_result, notes)
    bm25 = unwrap_leg_result("bm25", bm25_result, notes)
    graph = unwrap_leg_result("graph", graph_result, notes)

    # trộn các nhánh theo RRF, khử trùng theo id của nguồn
    candidates = to_candidates(merge_by_id(semantic, bm25, graph, POOL, corpus.id_key), corpus)
    # agent thấy chunk nào do đồ thị đề xuất
    graph_ids = {str(payload.get(corpus.id_key)) for payload in graph}
    for candidate in candidates:
        if candidate["_id"] in graph_ids:
            candidate["via_graph"] = True
    reranked = await rank_candidates(query, candidates, rerank_fn) if candidates else None
    return HybridResult(
        bm25_query=bm25_query,
        notes=notes,
        semantic=semantic,
        bm25=bm25,
        graph=graph,
        candidates=candidates,
        ranked=reranked if reranked is not None else candidates,
        reranked=reranked is not None,
    )
