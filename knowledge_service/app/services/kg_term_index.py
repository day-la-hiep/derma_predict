import asyncio
from typing import Any

from app.infra.embedding_client import EmbeddingClient
from app.infra.qdrant_client import QdrantVectorClient, build_filter


class KgTermIndex:
    """Tìm thuật ngữ đồ thị gần nghĩa với câu tả của người bệnh (Qdrant + embedding Qwen3)."""

    def __init__(self, qdrant: QdrantVectorClient, embedding: EmbeddingClient, collection: str) -> None:
        self._qdrant, self._embedding, self._collection = qdrant, embedding, collection

    async def search(self, queries: list[str], types: list[list[str]], limit: int) -> list[list[dict[str, Any]]]:
        """Mỗi query → `[{type, id, name, score}]` (cosine), chỉ trong các loại node cho phép; nhiều tên cùng node giữ điểm cao nhất."""
        if not queries:
            return []
        vectors = await asyncio.to_thread(self._embedding.embed_term_queries, queries)
        results = await asyncio.gather(*(
            self._qdrant.search(self._collection, vector, limit=limit * 3, query_filter=build_filter({}, {"type": allowed}))
            for vector, allowed in zip(vectors, types, strict=True)
        ))
        out: list[list[dict[str, Any]]] = []
        for points in results:
            best: dict[tuple[str, str], dict[str, Any]] = {}
            for p in points:
                payload = p.payload or {}
                key = (str(payload["type"]), str(payload["id"]))
                if key not in best or p.score > best[key]["score"]:
                    best[key] = {"type": key[0], "id": key[1], "name": payload.get("node_name") or payload.get("name"), "score": round(float(p.score), 3)}
            out.append(sorted(best.values(), key=lambda c: c["score"], reverse=True)[:limit])
        return out
