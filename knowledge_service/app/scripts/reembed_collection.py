import argparse
from typing import Any

from qdrant_client.models import PointStruct, SparseVector

from app.config.settings import settings
from app.infra.embedding_client import EmbeddingClient, get_endpoint
from app.infra.qdrant_client import QdrantVectorClient

_PAGE = 64


def get_text(payload: dict[str, Any], field: str) -> str:
    # Cùng văn bản bước index đã nhúng (context_text = đường mục lục + đoạn), thiếu thì lấy text
    return str(payload.get(field) or payload.get("text") or "")


def main() -> None:
    parser = argparse.ArgumentParser(description="Nhúng lại một collection Qdrant bằng embedding hiện tại (EMBEDDING_MODEL) sang collection mới; collection nguồn giữ nguyên.")
    parser.add_argument("--source", default="derma_document_chunks_v4")
    parser.add_argument("--target", default=settings.QDRANT_DOCUMENT_COLLECTION)
    parser.add_argument("--text-field", default="context_text")
    args = parser.parse_args()
    if args.source == args.target:
        parser.error("--target phải khác --source để giữ embedding cũ")
    get_endpoint()  # thiếu key thì dừng trước khi tạo collection đích rỗng
    qdrant = QdrantVectorClient.from_settings()
    client = qdrant.sync_client
    info = client.get_collection(args.source)
    sparse_names = tuple((info.config.params.sparse_vectors or {}).keys())
    qdrant.ensure_collection_sync(args.target, settings.EMBEDDING_DIM, keyword_index_fields=tuple(info.payload_schema),
                                  sparse_names=sparse_names)
    embedding = EmbeddingClient()
    total, written, offset = client.count(args.source, exact=True).count, 0, None
    while True:
        points, offset = client.scroll(args.source, limit=_PAGE, offset=offset, with_payload=True, with_vectors=list(sparse_names) or False)
        # chạy lại được sau khi dừng giữa chừng (vd hết quota): bỏ qua point đã có ở đích
        done: set = set()
        if points:
            existing = client.retrieve(args.target, ids=[point.id for point in points], with_payload=False)
            done = {point.id for point in existing}
        todo = [p for p in points if p.id not in done and get_text(p.payload or {}, args.text_field).strip()]
        if todo:
            vectors, _, _ = embedding.embed([get_text(p.payload or {}, args.text_field) for p in todo])
            client.upsert(args.target, wait=True, points=[
                PointStruct(id=p.id, payload=p.payload, vector={"": v, **{
                    name: vec for name, vec in (p.vector or {}).items() if isinstance(vec, SparseVector)  # type: ignore[union-attr]
                }}) for p, v in zip(todo, vectors, strict=True)
            ])
            written += len(todo)
        print(f"{args.target}: +{written} (đã duyệt tới {client.count(args.target, exact=True).count}/{total})", flush=True)
        if offset is None:
            break


if __name__ == "__main__":
    main()
