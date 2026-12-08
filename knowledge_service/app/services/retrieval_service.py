import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from qdrant_client.models import Filter, ScoredPoint

from app.infra.bm25 import SPARSE_NAME, encode_query
from app.infra.qdrant_client import QdrantVectorClient, build_filter

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetrievalFilter:
    eq: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())

    def merge(self, other: "RetrievalFilter | None") -> "RetrievalFilter":
        if other is None:
            return self
        return RetrievalFilter({**self.eq, **other.eq})


@dataclass(frozen=True)
class RetrievalCorpus:
    name: str
    collections: Callable[[], list[str]]
    # phải là model đã embed lúc index nguồn này, nếu không dense search so vector khác không gian; service không dùng
    embed_query: Callable[[str], Awaitable[list[float]]]
    base_filter: RetrievalFilter = RetrievalFilter()


def build_qdrant_filter(*filters: RetrievalFilter | None) -> Filter | None:
    merged = RetrievalFilter()
    for f in filters:
        merged = merged.merge(f)
    return build_filter(merged.eq)


class RetrievalService:
    def __init__(self, qdrant: QdrantVectorClient) -> None:
        self._qdrant = qdrant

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
