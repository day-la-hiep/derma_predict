import asyncio
import hashlib
import logging
import uuid
from collections.abc import Callable
from time import monotonic

from app.dto.base.document import DocumentChunk
from app.infra.llm_client import LLMClient, LLMError
from app.pipeline.standard_graph.extract import (
    OTHER_DISEASE, TermIndex, build_disease_name_index, drop_duplicate_candidates, extract_unit_async, find_subject,
)
from app.pipeline.standard_graph.schema import SCHEMA_VERSION, Chunk, Vocabulary
from app.repositories.document_repository import DocumentRepository

logger = logging.getLogger(__name__)


def get_book_chunks(repo: DocumentRepository, document_id: str) -> tuple[str, list[DocumentChunk], dict[str, str]]:
    files = repo.files_for(document_id)
    raw = files.get_bytes("chunks.jsonl")
    if raw is None:
        raise FileNotFoundError(f"MinIO thiếu {files.key('chunks.jsonl')}: chạy bước chunks của sách trước")
    chunks = [DocumentChunk.model_validate_json(line) for line in raw.splitlines() if line.strip()]
    return repo.get_title(document_id), chunks, {"source_object": files.key("chunks.jsonl"), "source_sha256": hashlib.sha256(raw).hexdigest()}


def split_units(chunks: list[DocumentChunk], subjects: dict[str, str | None], max_tokens: int) -> list[dict]:
    # Lô gom nhiều mục liền nhau của cùng một bệnh chủ thể (mỗi mục giữ path riêng trong payload) để chia phần prompt cố định;
    # chunk chưa có bệnh chủ thể vẫn gom theo từng mục như trước vì LLM phải tự nhận bệnh từ chữ
    units: list[dict] = []
    for c in chunks:
        subject = subjects[c.chunk_id]
        key = subject or "path:" + " > ".join(c.toc_path)
        if not units or units[-1]["key"] != key or units[-1]["tokens"] + c.tokens > max_tokens:
            units.append({"id": f"u{len(units) + 1:05d}", "key": key, "subject": subject, "path": c.toc_path, "chunk_ids": [], "tokens": 0})
        units[-1]["chunk_ids"].append(c.chunk_id)
        units[-1]["tokens"] += c.tokens
    return units


def get_unmatched_sections(chunks: list[DocumentChunk], subjects: dict[str, str | None]) -> list[dict]:
    """Mục cao nhất (dưới chương) có chunk mà chưa có bệnh chủ thể, kèm số chunk, để người duyệt biết bệnh nào chưa tra được."""
    counts: dict[str, int] = {}
    for c in chunks:
        if subjects[c.chunk_id] is None and len(c.toc_path) >= 2:
            title = " > ".join(c.toc_path[:2])
            counts[title] = counts.get(title, 0) + 1
    return [{"section": title, "chunks": count} for title, count in counts.items()]


def to_chunk(c: DocumentChunk) -> Chunk:
    # Chữ gộp khoảng trắng như câu trích để so nguyên văn; bệnh chủ thể để trống, LLM nêu theo từng mục
    return Chunk(id=c.chunk_id, section_id=(c.toc_node_ids or [""])[-1], title=" > ".join(c.toc_path), disease_id="",
                 page=c.page_start, original_page=c.page_start, text=" ".join(c.text.split()))


def get_diseases(values: Vocabulary) -> dict[str, dict]:
    return {d.id: {"id": d.id, "kind": "Disease", "disease_kind": d.disease_kind, "name_vi": d.name_vi, "name_en": d.name_en,
                   "synonyms": d.synonyms} for d in values.diseases}


def extract_book(
    repo: DocumentRepository, document_id: str, values: Vocabulary, llm: LLMClient, *,
    unit_tokens: int = 3000, limit_calls: int = 0, workers: int = 4,
    timeout_seconds: float = 75,
    on_progress: Callable[[int, int], None] = lambda _done, _total: None,
) -> dict:
    """Trích candidate của sách để CLI và worker dùng cùng quy tắc."""
    if not values.diseases:
        raise ValueError("Bộ thuật ngữ cần có danh sách bệnh để trích đồ thị.")
    diseases = get_diseases(values)
    title, book_chunks, source_ref = get_book_chunks(repo, document_id)
    chunks = {c.chunk_id: to_chunk(c) for c in book_chunks}
    disease_names = build_disease_name_index(diseases)
    subjects = {c.chunk_id: find_subject(c.toc_path, disease_names, diseases) for c in book_chunks}
    units = split_units(book_chunks, subjects, unit_tokens)
    # Bài của bệnh ngoài phạm vi: không gọi LLM, dữ kiện trong đó không thuộc bệnh nào của bộ
    other_units = [unit for unit in units if unit["subject"] == OTHER_DISEASE]
    units = [unit for unit in units if unit["subject"] != OTHER_DISEASE]
    if limit_calls:  # chạy thử: lấy rải đều khắp sách, vì đầu sách thường là phần tổng quát
        units = [units[i * len(units) // limit_calls] for i in range(min(limit_calls, len(units)))]
    index = TermIndex(values)

    candidates: list[dict] = []
    failed: list[str] = []
    elapsed = monotonic()

    async def process_units() -> None:
        gate = asyncio.Semaphore(workers)
        on_progress(0, len(units))
        async with llm.json_session(timeout=timeout_seconds, concurrency=workers) as call_llm_json:
            async def extract_chunks(chunk_ids: list[str], subject: str | None) -> list[dict]:
                try:
                    return await extract_unit_async([chunks[i] for i in chunk_ids], diseases, index, call_llm_json, subject=subject)
                except LLMError as exc:
                    if len(chunk_ids) == 1 or "JSON" not in str(exc):
                        raise
                    # Lô nhiều chunk có thể vượt độ dài đầu ra JSON; tách đôi mà vẫn giữ bệnh chủ thể và trang nguồn.
                    middle = len(chunk_ids) // 2
                    logger.warning("Tách lô %d chunk sau lỗi LLM để trích lại", len(chunk_ids))
                    first = await extract_chunks(chunk_ids[:middle], subject)
                    return first + await extract_chunks(chunk_ids[middle:], subject)

            async def run(unit: dict) -> tuple[dict, list[dict], bool]:
                async with gate:
                    try:
                        items = await extract_chunks(unit["chunk_ids"], unit["subject"])
                        return unit, items, True
                    except LLMError as exc:
                        logger.warning("Lô %s (%s) lỗi LLM: %s", unit["id"], " > ".join(unit["path"]), exc)
                        return unit, [], False

            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(run(unit)) for unit in units]
                for done, future in enumerate(asyncio.as_completed(tasks), 1):
                    unit, items, success = await future
                    if not success:
                        failed.append(unit["id"])
                    store_items(unit, items)
                    await asyncio.to_thread(on_progress, done, len(units))

    def store_items(unit: dict, items: list[dict]) -> None:
        for item in items:
            chunk = chunks[item.pop("chunk_id", unit["chunk_ids"][0])]
            for row in item.get("more_quotes", []):
                row["original_page"] = chunks[row["chunk_id"]].original_page
            status = "invalid" if "error" in item else ("unresolved" if "unresolved" in item else "candidate")
            candidate = {"status": status, "source": {
                "document_id": document_id, "title": title, "chunk_id": chunk.id, "section_title": chunk.title,
                "original_page": chunk.original_page, "disease_id": item.pop("disease_id", None),
            }, **item}
            # id chỉ để theo dõi đã duyệt / đã nạp qua các lần chạy lại; mục trùng do drop_duplicate_candidates và merge_rerun lo
            # Candidate hợp lệ mặc định được nhận; người duyệt đổi mục sai thành "rejected"
            candidates.append({**candidate, "id": str(uuid.uuid4()), "decision": "approved" if status == "candidate" else "pending"})

    asyncio.run(process_units())

    approved = [candidate for candidate in candidates if candidate.get("decision") == "approved"]
    _, duplicates = drop_duplicate_candidates(approved)
    duplicate_ids = {row["id"] for row in duplicates}
    return {
        "schema_version": SCHEMA_VERSION, "values_version": values.version, "model": llm.model_id,
        "book": {"document_id": document_id, "title": title, **source_ref},
        "units": len(units), "failed_units": sorted(failed), "reviewer": "",
        "subject_chunks": sum(1 for subject in subjects.values() if subject not in (None, OTHER_DISEASE)),
        "unmatched_sections": get_unmatched_sections(book_chunks, subjects),
        "other_disease_sections": sorted({" > ".join(unit["path"]) for unit in other_units}),
        "elapsed_seconds": round(monotonic() - elapsed, 1), "llm_stats": dict(llm.stats),
        "duplicates": duplicates,
        "candidates": sorted((c for c in candidates if c["id"] not in duplicate_ids), key=lambda c: (c["source"]["original_page"], c["source"]["chunk_id"], c["status"])),
    }
