from typing import Any

from qdrant_client.models import PointStruct

from app.infra.bm25 import SPARSE_NAME, encode_document
from app.infra.qdrant_client import QdrantVectorClient, eq_filter, get_point_id

_PAYLOAD_KEYS = ("chunk_id", "seq", "document_id", "text", "context_text", "toc_path", "toc_node_ids",
                 "figure_ids", "level", "pages_hint", "boundary", "suspect", "page_start", "page_end", "page_printed_start", "page_printed_end",
                 "tokens", "chars")


class DocumentChunkIndex:
    def __init__(self, qdrant: QdrantVectorClient, collection: str) -> None:
        self._qdrant, self.collection = qdrant, collection

    def ensure_collection(self, dim: int) -> None:
        self._qdrant.ensure_collection_sync(self.collection, dim, keyword_index_fields=("document_id",), sparse_names=(SPARSE_NAME,))

    def delete_chunks(self, document_id: str) -> None:
        """Xoá mọi point của tài liệu (no-op khi collection chưa có)."""
        self._qdrant.delete_by_filter_sync(self.collection, eq_filter("document_id", document_id))

    def upsert_chunks(self, document_id: str, chunks: list[dict[str, Any]], vectors: list[list[float]], extra: dict[str, Any]) -> None:
        points: list[PointStruct] = []
        for chunk, dense_vector in zip(chunks, vectors, strict=True):
            point_id = get_point_id(chunk["chunk_id"])
            text = str(chunk.get("context_text") or chunk.get("text") or "")
            sparse_vector = encode_document(text)

            payload = {key: chunk.get(key) for key in _PAYLOAD_KEYS}
            payload["document_id"] = document_id
            payload.update(extra)

            # Qdrant dùng tên rỗng cho vector dense mặc định.
            point = PointStruct(
                id=point_id,
                vector={"": dense_vector, SPARSE_NAME: sparse_vector},
                payload=payload,
            )
            points.append(point)

        self._qdrant.upsert_points_sync(self.collection, points)
