import argparse
import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from minio.commonconfig import CopySource
from qdrant_client import QdrantClient

from app.api.deps import get_document_ingest_pipeline_service, get_document_repository, get_minio_client, get_neo4j_client
from app.config.settings import settings
from app.pipeline.document_ingest.graph_quality import BYT_DOCUMENT_ID
from app.scripts.tag_chunk_diseases import count_mentions, write_mentions


def backup_sources(directory: Path) -> dict[str, Any]:
    repo = get_document_repository()
    minio = get_minio_client()
    manifest: dict[str, Any] = {"created_at": datetime.now(timezone.utc).isoformat(), "collection": settings.QDRANT_DOCUMENT_COLLECTION,
                                "archive_prefix": f"archive/{directory.name}/", "documents": [], "copies": []}
    names = ("source.pdf", "pages.jsonl", "toc.auto.json", "toc.json", "chunks.jsonl", "triples.auto.jsonl", "triples.jsonl", "index.json", "graph_index.json",
             "graph/units.json", "graph/stats.json", "graph/chunk_diseases.json", "graph/verification_rejected.json")
    for document_id in repo.list_ids():
        files = repo.files_for(document_id)
        profile = repo.get_profile(document_id)
        if profile is None:
            raise RuntimeError(f"Thiếu profile tài liệu {document_id}")
        manifest["documents"].append({"detail": repo.get_detail(document_id), "profile": profile.model_dump(mode="json"),
                                      "overrides": {stage: repo.overrides.get(document_id, stage) for stage in ("toc", "graph")}})
        for name in names:
            size = files.size(name)
            if size is None:
                continue
            key = manifest["archive_prefix"] + files.key(name)
            minio.client.copy_object(files.bucket, key, CopySource(files.bucket, files.key(name)))
            if minio.size(files.bucket, key) != size:
                raise RuntimeError(f"Bản sao không khớp kích thước: {key}")
            manifest["copies"].append({"bucket": files.bucket, "key": key, "size": size})
    neo4j = get_neo4j_client()
    rows = neo4j.run_sync("MATCH (x)-[r]->(y) WHERE r.source = 'DOC' RETURN labels(x) AS x_labels, properties(x) AS x, type(r) AS relation, properties(r) AS edge, labels(y) AS y_labels, properties(y) AS y")
    (directory / "doc_edges.json").write_text(json.dumps(rows, ensure_ascii=False, default=str), encoding="utf-8")
    client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None)
    try:
        snapshot = client.create_snapshot(settings.QDRANT_DOCUMENT_COLLECTION)
        if snapshot is None:
            raise RuntimeError("Qdrant chưa tạo được snapshot, chưa được phép chạy lại pipeline.")
        manifest["qdrant_snapshot"] = snapshot.model_dump(mode="json")
        manifest["point_count_before"] = client.count(settings.QDRANT_DOCUMENT_COLLECTION, exact=True).count
    finally:
        client.close()
    manifest["doc_edge_count"] = len(rows)
    for name in ("doc_edges.json",):
        minio.put_file(settings.MINIO_DOCUMENTS_BUCKET, manifest["archive_prefix"] + name, directory / name, "application/json")
    (directory / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    minio.put_file(settings.MINIO_DOCUMENTS_BUCKET, manifest["archive_prefix"] + "manifest.json", directory / "manifest.json", "application/json")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy lại duy nhất nguồn Bộ Y tế; snapshot trước khi thay artifact, không đổi phạm vi retrieval.")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approve", action="store_true", help="xác nhận các stage đã chạy xong theo yêu cầu người vận hành, không phải bác sĩ duyệt")
    parser.add_argument("--directory", type=Path, default=Path("../tmp/source_archives") / ("byt_refresh_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    repo = get_document_repository()
    print(json.dumps({"target": BYT_DOCUMENT_ID, "title": repo.get_title(BYT_DOCUMENT_ID), "collection": settings.QDRANT_DOCUMENT_COLLECTION,
                      "stages": ["ingest", "toc", "chunks", "graph", "index", "graph_index"], "archive": str(args.directory), "apply": args.apply}, ensure_ascii=False), flush=True)
    if not args.apply:
        return
    args.directory.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((args.directory / "manifest.json").read_text()) if (args.directory / "manifest.json").exists() else backup_sources(args.directory)
    print(f"BACKUP OK: {manifest['archive_prefix']}", flush=True)
    profile = repo.get_profile(BYT_DOCUMENT_ID)
    if profile is None:
        raise RuntimeError("Thiếu profile nguồn Bộ Y tế.")
    profile.language = "vi"
    if "317-330" not in profile.extraction.noise_pages:
        profile.extraction.noise_pages.append("317-330")
    repo.update_meta(BYT_DOCUMENT_ID, profile=profile.model_dump(mode="json"))
    pipeline = get_document_ingest_pipeline_service()
    results = json.loads((args.directory / "results.json").read_text()) if (args.directory / "results.json").exists() else {}
    for stage in ("ingest", "toc", "chunks", "graph", "index", "graph_index"):
        if stage in results:
            continue
        print(f"START {stage}", flush=True)
        options = {"pages": "4-6"} if stage == "toc" else {}
        results[stage] = pipeline.run_stage(BYT_DOCUMENT_ID, stage, options, force=True)
        (args.directory / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(f"DONE {stage}: {json.dumps(results[stage], ensure_ascii=False, default=str)}", flush=True)
    files = repo.files_for(BYT_DOCUMENT_ID)
    tags = files.read_json("graph/chunk_diseases.json", {})
    counts = count_mentions(tags)
    client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None)
    try:
        points, offset = client.scroll(settings.QDRANT_DOCUMENT_COLLECTION, limit=256, with_vectors=False,
                                        with_payload=["document_id", "primary_disease_ids", "mentioned_disease_ids"])
        while True:
            for point in points:
                payload = point.payload or {}
                if payload.get("document_id") != BYT_DOCUMENT_ID:
                    for node_id in set(payload.get("primary_disease_ids") or []) | set(payload.get("mentioned_disease_ids") or []):
                        raw = node_id.removeprefix("disease:")
                        counts[raw] = counts.get(raw, 0) + 1
            if offset is None:
                break
            points, offset = client.scroll(settings.QDRANT_DOCUMENT_COLLECTION, limit=256, offset=offset, with_vectors=False,
                                           with_payload=["document_id", "primary_disease_ids", "mentioned_disease_ids"])
    finally:
        client.close()
    asyncio.run(write_mentions(counts))
    if args.approve:
        for stage in ("ingest", "toc", "chunks", "graph", "index", "graph_index"):
            status = repo.status(BYT_DOCUMENT_ID)["stages"][stage]["state"]
            if status == "pending_review":
                pipeline.approve(BYT_DOCUMENT_ID, stage)
            elif status != "approved":
                raise RuntimeError(f"Không thể approve {stage}: {status}")
        (args.directory / "operator_approval.json").write_text(json.dumps({"approved_at": datetime.now(timezone.utc).isoformat(),
                "basis": "Người dùng yêu cầu approve sau full run; không phải duyệt lâm sàng", "stages": list(results)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"FULL BYT PIPELINE COMPLETE; operator_approved={args.approve}; chưa bác sĩ duyệt; các nguồn khác vẫn giữ nguyên.", flush=True)


if __name__ == "__main__":
    main()
