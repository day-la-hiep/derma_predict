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
    legs = [knowledge.search_semantic(query, LEG_LIMIT), knowledge.search_bm25(bm25_query, LEG_LIMIT)]
    terms = list(dict.fromkeys(entity.text for entity in entities if entity.text))[:20]
    # không nhận được thực thể nào thì không có nút để đi trên đồ thị
    if terms:
        legs.append(knowledge.search_graph(terms, LEG_LIMIT))
    results = await asyncio.gather(*legs, return_exceptions=True)
    found = [unwrap_leg_result(name, result) for name, result in zip(("semantic", "bm25", "graph"), results)]

    # trộn các nhánh theo RRF, khử trùng theo id của nguồn
    candidates = to_candidates(merge_by_id(*found, limit=POOL))
    reranked = await rerank_candidates(query, candidates) if candidates else None
    return reranked if reranked is not None else candidates
