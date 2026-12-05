def rrf(*rankings: list[str]) -> dict[str, float]:
    """Điểm RRF theo id"""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (_RRF_K + rank)
    return scores
# ...
async def run_hybrid(
    query: str,
    *,
    corpus: Corpus = DOCUMENT_CORPUS,
    semantic_fn: Callable[[str, int], Awaitable[Payloads]] | None = None,
    bm25_fn: Callable[[str, int], Awaitable[Payloads]] | None = None,
    entities_fn: Callable[[str], Awaitable[list[ExtractedEntity]]] | None = None,
    graph_fn: Callable[[list[ExtractedEntity], int], Awaitable[Payloads]] | None = None,
) -> HybridResult:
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
    reranked = await rerank_candidates(query, candidates) if candidates else None
    return HybridResult(
        # ...
        candidates=candidates,
        ranked=reranked if reranked is not None else candidates,
        reranked=reranked is not None,
    )
# ...
async def rerank_candidates(query: str, candidates: Payloads) -> Payloads | None:
    """Chấm điểm qua OpenRouter và xếp lại ứng viên, hoặc trả None để giữ thứ tự RRF."""
    if not settings.RERANKER_MODEL:
        return None  # tắt rerank: giữ thứ tự RRF
    passages = [candidate["_passage"] for candidate in candidates]
    # reranker trả 400 cho cả lô nếu query hoặc một đoạn rỗng: chỉ gửi đoạn có chữ, đoạn rỗng giữ điểm 0
    kept = [index for index, passage in enumerate(passages) if passage.strip()]
    # ...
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
