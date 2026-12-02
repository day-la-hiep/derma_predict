_FOLD_WEIGHT = 0.3
# ...
def encode_query(text: str, language: str = "mixed") -> SparseVector:
    """Từ chính trọng số 1, từ bỏ dấu `_FOLD_WEIGHT`; Qdrant nhân IDF của từ đó khi tính điểm."""
    tokens, folds = tokenize_with_folds(text, language, all_tokens=True)
    weights: dict[int, float] = {}
    weighted_tokens = [(token, 1.0) for token in tokens] + [(token, _FOLD_WEIGHT) for token in folds]
    for token, weight in weighted_tokens:
        token_id = get_token_id(token)
        weights[token_id] = max(weights.get(token_id, 0.0), weight)
    return SparseVector(indices=list(weights), values=list(weights.values()))
# ...
    async def sparse(
        self, corpus: RetrievalCorpus, *, query: str, limit: int, filter: RetrievalFilter | None = None
    ) -> list[ScoredPoint]:
        points: list[ScoredPoint] = []
        for name in corpus.collections():
            if not await self._qdrant.has_sparse_vector(name, SPARSE_NAME):
                logger.warning("[retrieval:%s] bỏ qua nhánh BM25 của collection %s: không có sparse vector %s", corpus.name, name, SPARSE_NAME)
                continue
            points += await self._qdrant.search_sparse(
                name, encode_query(query), using=SPARSE_NAME, limit=limit, query_filter=build_qdrant_filter(corpus.base_filter, filter)
            )
        return sorted(points, key=lambda p: p.score, reverse=True)[:limit]
