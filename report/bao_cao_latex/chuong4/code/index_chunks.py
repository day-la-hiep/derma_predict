BATCH = 64

# ...

class DocumentStageRunner:
    # ...
    async def index_document_chunks(self, document_id: str, on_progress: Callable[[int, int, str], None] = lambda *_: None) -> dict[str, Any]:
        """Embedding + nạp Qdrant từ `chunks.jsonl`; không ghi trạng thái stage nên reindex dùng lại được."""
        files = self._repo.files_for(document_id)
        chunks = files.read_jsonl("chunks.jsonl")
        # ...
        extra: dict[str, Any] = {
            "document_title": self._repo.get_title(document_id),
            "source_bucket": files.bucket,
            "source_pdf": files.key("source.pdf"),
        }
        # ...
        embeddings, dim, model = await step4_index.embed_chunks(chunks, self._embedding, lambda done, _t, msg: on_progress(done, total, msg))
        index = self.documents.chunks
        await asyncio.to_thread(index.ensure_collection, dim)
        await asyncio.to_thread(index.delete_chunks, document_id)  # bỏ các đoạn cũ của tài liệu (đã đổi hoặc không còn)
        batch = step4_index.BATCH
        for i in range(0, len(chunks), batch):
            await asyncio.to_thread(index.upsert_chunks, document_id, chunks[i : i + batch], embeddings[i : i + batch], extra)
        # ...
        return {"points": stored, "collection": info["collection"], "embedding_model": model, "dimension": dim}

# ...

class DocumentChunkIndex:
    # ...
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
