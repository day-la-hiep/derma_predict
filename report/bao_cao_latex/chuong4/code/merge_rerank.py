def rrf(*rankings: list[str]) -> dict[str, float]:
    """Điểm RRF theo id"""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (_RRF_K + rank)
    return scores
# ...
    bm25_query = expand_query(query, entities)
    semantic_result, bm25_result, graph_result = await asyncio.gather(
        semantic_fn(query, LEG_LIMIT), bm25_fn(bm25_query, LEG_LIMIT), graph_fn(entities, LEG_LIMIT), return_exceptions=True
    )
    semantic = unwrap_leg_result("semantic", semantic_result, notes)
    bm25 = unwrap_leg_result("bm25", bm25_result, notes)
    graph = unwrap_leg_result("graph", graph_result, notes)

    # trộn các nhánh theo RRF, khử trùng theo id của nguồn
    candidates = to_candidates(merge_by_id(semantic, bm25, graph, POOL, corpus.id_key), corpus)
# ...
    reranked = await rank_candidates(query, candidates, rerank_fn) if candidates else None
# ...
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
