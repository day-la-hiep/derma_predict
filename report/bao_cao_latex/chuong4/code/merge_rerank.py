def rrf(*rankings: list[str]) -> dict[str, float]:
    """Điểm RRF theo id"""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (_RRF_K + rank)
    return scores
# ...
async def run_hybrid(query: str) -> Payloads:
    knowledge = get_knowledge_client()
    # trích thực thể một lần để mở rộng query BM25 (Việt–Anh)
    try:
        entities = await extract_entities(query)
    except Exception as exc:  # noqa: BLE001
        logger.error("[hybrid] không trích được thực thể để mở rộng query: %s", exc, exc_info=True)
        entities = []
    bm25_query = expand_query(query, entities)
    semantic_result, bm25_result = await asyncio.gather(
        knowledge.search_semantic(query, LEG_LIMIT), knowledge.search_bm25(bm25_query, LEG_LIMIT), return_exceptions=True
    )
    semantic = unwrap_leg_result("semantic", semantic_result)
    bm25 = unwrap_leg_result("bm25", bm25_result)

    # trộn các nhánh theo RRF, khử trùng theo id của nguồn
    candidates = to_candidates(merge_by_id(semantic, bm25, POOL))
    reranked = await rerank_candidates(query, candidates) if candidates else None
    return reranked if reranked is not None else candidates
