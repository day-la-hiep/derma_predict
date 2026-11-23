"""CLI trích xuất, duyệt, phát hành và đọc graph chuẩn."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from pypdf import PdfReader
from pydantic import TypeAdapter

from app.config.settings import settings
from app.infra.llm_client import LLMClient
from app.infra.neo4j_client import Neo4jClient
from app.pipeline.document_ingest.textutil import pdftotext_pages
from app.pipeline.standard_kb.extract import TermIndex, build_chunks, extract_chunk, normalize_draft, validate_scope
from app.pipeline.standard_kb.schema import CORE_TYPES, SCHEMA_VERSION, Book, Normalization, Review, Scope, SourceDraft, Term, Vocabulary
from app.services.standard_kb_service import (
    build_release, candidate_id, disease_profile, publish_release, resolve_patient_facts, snapshot_id,
)


def _read_source(args: argparse.Namespace, book: Book) -> tuple[list[str], dict[str, str]]:
    if args.minio_document_id:
        from app.api.deps import get_document_repository

        files = get_document_repository().files_for(args.minio_document_id)
        raw = files.get_bytes("pages.jsonl")
        if raw is None:
            raise FileNotFoundError(f"MinIO thiếu {files.key('pages.jsonl')}")
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        by_page = {row["page"]: row["text"] for row in rows}
        if len(by_page) != len(rows):
            raise ValueError("pages.jsonl có số trang bị trùng")
        missing = sorted(set(book.original_pages) - by_page.keys())
        if missing:
            raise ValueError(f"pages.jsonl thiếu các trang trong TOC: {missing}")
        return [by_page[page] or "" for page in book.original_pages], {
            "source_kind": "minio_pages", "source_object": files.key("pages.jsonl"),
            "source_bucket": files.bucket, "source_sha256": hashlib.sha256(raw).hexdigest(),
        }
    with args.pdf.open("rb") as source:
        pdf_hash = hashlib.file_digest(source, "sha256").hexdigest()
    pages = pdftotext_pages(args.pdf, layout=False)
    if len(pages) != len(PdfReader(args.pdf).pages):
        raise ValueError("Text extraction không bảo toàn số trang PDF")
    return pages, {"source_kind": "pdf", "source_object": args.pdf.name, "source_sha256": pdf_hash}


def extract(args: argparse.Namespace) -> None:
    book = Book.model_validate_json(args.toc.read_text())
    vocabulary_bytes, scope_bytes = args.vocabulary.read_bytes(), args.scope.read_bytes()
    vocabulary = Vocabulary.model_validate_json(vocabulary_bytes)
    scope = Scope.model_validate_json(scope_bytes)
    diseases = validate_scope(scope)
    normalization = Normalization.model_validate_json(args.normalization.read_bytes()) if args.normalization else None
    if normalization:
        if any(term.kind not in CORE_TYPES for term in vocabulary.terms):
            raise ValueError("Vocabulary MVP chỉ chứa các loại node core")
        if normalization.scope_sha256 != hashlib.sha256(scope_bytes).hexdigest() or (
            normalization.vocabulary_sha256 != hashlib.sha256(vocabulary_bytes).hexdigest()
        ):
            raise ValueError("Bản duyệt chuẩn hoá không khớp với scope và vocabulary hiện tại")
        required_ids = set(diseases) | {term.id for term in vocabulary.terms}
        if normalization.values.keys() != required_ids:
            raise ValueError("Bản duyệt chuẩn hoá cần quyết định cho mọi ID trong scope và vocabulary")
        for key, node in diseases.items():
            node["standard_ids"] = normalization.values[key].standard_ids
    source_term = Term(id=f"source:{book.document_id}", kind="KBSource", name_vi=book.title,
                       name_en=book.title, source=book.edition)
    index = TermIndex(vocabulary.model_copy(update={"terms": [*vocabulary.terms, source_term]}),
                      normalization.values if normalization else None)
    pages, source_ref = _read_source(args, book)
    chunks = list(build_chunks(
        book, pages, {key for key, info in diseases.items() if info["disease_kind"] != "group"}, source_ref["source_sha256"],
    ))
    drafts = TypeAdapter(list[SourceDraft]).validate_json(args.drafts.read_bytes()) if args.drafts else None
    if drafts is not None and not drafts:
        raise ValueError("File drafts cần có ít nhất một mục")
    remaining = dict(enumerate(drafts or []))
    llm = LLMClient(args.model or settings.AGENT_MODEL) if drafts is None else None
    snapshot = {
        "schema_version": SCHEMA_VERSION, "scope_version": scope.version,
        "vocabulary_version": vocabulary.version, "scope": scope.model_dump(),
        "vocabulary": vocabulary.model_dump(), "book": book.model_dump(), "source": source_ref,
        "model": llm.model_id if llm else "source-drafts", "chunk_count": len(chunks),
        "normalization": normalization.model_dump() if normalization else None,
    }
    candidates: dict[str, dict] = {}
    for chunk in chunks:
        source_data = {
            "document_id": book.document_id, "title": book.title, "edition": book.edition,
            **source_ref, "chunk_id": chunk.id, "section_id": chunk.section_id,
            "section_title": chunk.title, "page": chunk.page, "original_page": chunk.original_page,
            "disease_id": chunk.disease_id,
        }
        matches = [i for i, draft in remaining.items() if draft.section_id == chunk.section_id and
                   draft.original_page == chunk.original_page and " ".join(draft.draft.quote.split()) in chunk.text]
        items = (extract_chunk(chunk, diseases, index, llm.complete_json, core_only=True) if llm else
                 [normalize_draft(remaining.pop(i).draft, chunk, diseases, index, core_only=True)
                  for i in matches])
        for item in items:
            status = "invalid" if "error" in item else ("unresolved" if "unresolved" in item else "candidate")
            candidate = {"status": status, "source": source_data, **item}
            ident = candidate_id(candidate)
            candidates[ident] = {**candidate, "id": ident}
    if remaining:
        raise ValueError("Draft không khớp đoạn nguồn: " + ", ".join(
            f"{draft.section_id}@{draft.original_page}" for draft in remaining.values()
        ))
    snapshot["candidates"] = list(candidates.values())
    snapshot["snapshot"] = snapshot_id(snapshot)
    # Chỉ công bố file sau khi đã ghi xong và chưa có tiến trình khác tạo cùng đường dẫn.
    args.out.parent.mkdir(parents=True, exist_ok=True)
    output = NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.out.parent, delete=False)
    temp = Path(output.name)
    try:
        with output:
            json.dump(snapshot, output, ensure_ascii=False, indent=2)
        args.out.hardlink_to(temp)
    finally:
        temp.unlink()
    print(f"{args.out}: {len(chunks)} chunks, {len(candidates)} kết quả (candidate/unresolved/invalid)")


async def read_patient(args: argparse.Namespace, neo: Neo4jClient) -> None:
    from app.services.patient_fact_graph_service import PatientFactGraphService

    result = await PatientFactGraphService(neo).get_current_facts(args.patient_id, include_history=args.include_history)
    facts = await resolve_patient_facts(neo, args.release, [f.model_dump(mode="json") for f in result.facts])
    print(json.dumps({"lesions": [item.model_dump(mode="json") for item in result.lesions],
                      "facts": facts}, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("extract", help="Trích từ PDF hoặc pages.jsonl trong MinIO")
    source = stage.add_mutually_exclusive_group(required=True)
    source.add_argument("--pdf", type=Path)
    source.add_argument("--minio-document-id")
    normalization = stage.add_mutually_exclusive_group(required=True)
    normalization.add_argument("--normalization", type=Path, help="Bản duyệt bộ value trước khi tạo MVP")
    normalization.add_argument("--pilot", action="store_true", help="Thử cấu trúc với vocabulary đang chuẩn bị")
    for opt in ("toc", "scope", "vocabulary", "out"):
        stage.add_argument(f"--{opt}", type=Path, required=True)
    stage.add_argument("--model", default="")
    stage.add_argument("--drafts", type=Path, help="Dùng các draft đã chọn theo mục, trang và câu trích")
    release = commands.add_parser("publish", help="Phát hành các candidate đã duyệt")
    release.add_argument("--snapshot", required=True, type=Path, action="append")
    release.add_argument("--review", required=True, type=Path, action="append")
    evidence = commands.add_parser("profile", help="Đọc quan hệ và bằng chứng đã duyệt của một bệnh")
    evidence.add_argument("--release", required=True)
    evidence.add_argument("--disease-id", required=True)
    patient = commands.add_parser("sync-patient", help="Đọc fact của một hồ sơ cùng ID đã đối chiếu")
    patient.add_argument("--release", required=True)
    patient.add_argument("--patient-id", required=True)
    patient.add_argument("--include-history", action="store_true")
    args = parser.parse_args()
    if args.command == "extract":
        if args.out.exists():
            parser.error(f"File đầu ra đã tồn tại: {args.out}")
        extract(args)
        return
    neo = Neo4jClient.from_settings()
    if args.command == "sync-patient":
        async def run() -> None:
            try:
                await read_patient(args, neo)
            finally:
                await neo.close()
        asyncio.run(run())
        return
    try:
        if args.command == "publish":
            if len(args.snapshot) != len(args.review):
                parser.error("Mỗi --snapshot cần một --review theo cùng thứ tự")
            spec = build_release([
                (json.loads(snapshot.read_text()), Review.model_validate_json(review.read_text()))
                for snapshot, review in zip(args.snapshot, args.review, strict=True)
            ])
            publish_release(neo, spec)
            print(spec["id"])
        elif args.command == "profile":
            print(json.dumps(disease_profile(neo, args.release, args.disease_id), ensure_ascii=False, indent=2))
    finally:
        asyncio.run(neo.close())


if __name__ == "__main__":
    main()
