# Mẫu câu tra giáo trình; đoạn giáo trình khi lập chỉ mục để nguyên
_QUERY_TEMPLATE = (
    "Yêu cầu: Cho một câu hỏi da liễu bằng tiếng Việt, "
    "hãy truy xuất các đoạn giáo trình liên quan có thể trả lời câu hỏi đó\nTruy vấn: {}"
)
# ...
    async def aembed_query(self, text: str) -> list[float]:
        return await self.enqueue_text(_QUERY_TEMPLATE.format(text))
# ...
    async def dense(
        self, corpus: RetrievalCorpus, *, vector: list[float], limit: int, filter: RetrievalFilter | None = None
    ) -> list[ScoredPoint]:
        query_filter = build_qdrant_filter(corpus.base_filter, filter)
        points: list[ScoredPoint] = []
        for name in corpus.collections():
            # collection cũ (vd 384 chiều) không so được với embedding hiện tại; query vào sẽ 400 làm hỏng cả nhánh semantic
            size = await self._qdrant.dense_size(name)
            if size != len(vector):
                logger.warning("[retrieval:%s] bỏ qua collection %s: vector %s chiều, query %d chiều", corpus.name, name, size, len(vector))
                continue
            found = await self._qdrant.search(name, vector, limit=limit, query_filter=query_filter)
            points += found
        return sorted(points, key=lambda p: p.score, reverse=True)[:limit]
