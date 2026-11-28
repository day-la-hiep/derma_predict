"""Trích dữ kiện từ các chunk sách và chuẩn bị kết quả để nạp graph."""
import asyncio
import hashlib
import logging
from collections.abc import Callable
from time import monotonic

from app.dto.base.document import DocumentChunk
from app.infra.llm_client import LLMClient, LLMError
from app.pipeline.standard_graph.extract import TermIndex, extract_unit_async
from app.pipeline.standard_graph.schema import SCHEMA_VERSION, Chunk, Vocabulary
from app.repositories.document_repository import DocumentRepository
from app.services.standard_graph_service import candidate_id

logger = logging.getLogger(__name__)


def get_book_chunks(repo: DocumentRepository, document_id: str) -> tuple[str, list[DocumentChunk], dict[str, str]]:
    files = repo.files_for(document_id)
    raw = files.get_bytes("chunks.jsonl")
    if raw is None:
        raise FileNotFoundError(f"MinIO thiếu {files.key('chunks.jsonl')}: chạy bước chunks của sách trước")
    chunks = [DocumentChunk.model_validate_json(line) for line in raw.splitlines() if line.strip()]
    return repo.get_title(document_id), chunks, {"source_object": files.key("chunks.jsonl"), "source_sha256": hashlib.sha256(raw).hexdigest()}


def split_units(chunks: list[DocumentChunk], size: int) -> list[dict]:
    # Lô không vượt ranh giới mục nhỏ nhất (toc_path đầy đủ) để câu trích không lẫn giữa hai mục
    units: list[dict] = []
    for c in chunks:
        if not units or units[-1]["path"] != c.toc_path or len(units[-1]["chunk_ids"]) >= size:
            units.append({"id": f"u{len(units) + 1:05d}", "path": c.toc_path, "chunk_ids": []})
        units[-1]["chunk_ids"].append(c.chunk_id)
    return units


def to_chunk(c: DocumentChunk) -> Chunk:
    # Chữ gộp khoảng trắng như câu trích để so nguyên văn; bệnh chủ thể để trống, LLM nêu theo từng mục
    return Chunk(id=c.chunk_id, section_id=(c.toc_node_ids or [""])[-1], title=" > ".join(c.toc_path), disease_id="",
                 page=c.page_start, original_page=c.page_start, text=" ".join(c.text.split()))


def get_diseases(values: Vocabulary) -> dict[str, dict]:
    return {d.id: {"id": d.id, "kind": "Disease", "disease_kind": d.disease_kind, "name_vi": d.name_vi, "name_en": d.name_en,
                   "synonyms": d.synonyms} for d in values.diseases}


def extract_book(
    repo: DocumentRepository, document_id: str, values: Vocabulary, llm: LLMClient, *,
    chunks_per_call: int = 3, limit_calls: int = 0, workers: int = 4,
    timeout_seconds: float = 75,
    on_progress: Callable[[int, int], None] = lambda _done, _total: None,
) -> dict:
    """Trích candidate của sách để CLI và worker dùng cùng quy tắc.

    Args:
        repo: Repository cung cấp tài liệu và file chunk.
        document_id: ID sách đã chia đoạn.
        values: Bộ value chuẩn dùng để tra ID.
        llm: Client trích dữ kiện theo lô.
        chunks_per_call: Số chunk tối đa mỗi lô.
        limit_calls: Số lô lấy mẫu. Giá trị 0 xử lý cả sách.
        workers: Số lượt trích có thể chạy song song.
        timeout_seconds: Thời hạn một lượt gọi LLM tính bằng giây.
        on_progress: Hàm nhận số lô đã xử lý và tổng số lô.

    Returns:
        Dữ liệu staging của sách, gồm candidate và danh sách lô lỗi.
    """
    if not values.diseases:
        raise ValueError("Cần graph-values.json (đầu ra build_graph_values build) có danh sách bệnh")
    diseases = get_diseases(values)
    title, book_chunks, source_ref = get_book_chunks(repo, document_id)
    chunks = {c.chunk_id: to_chunk(c) for c in book_chunks}
    units = split_units(book_chunks, chunks_per_call)
    if limit_calls:  # chạy thử: lấy rải đều khắp sách, vì đầu sách thường là phần tổng quát
        units = [units[i * len(units) // limit_calls] for i in range(min(limit_calls, len(units)))]
    index = TermIndex(values)

    candidates: dict[str, dict] = {}
    failed: list[str] = []
    elapsed = monotonic()

    async def process_units() -> None:
        gate = asyncio.Semaphore(workers)
        on_progress(0, len(units))
        async with llm.json_session(timeout=timeout_seconds, concurrency=workers) as call_llm_json:
            async def run(unit: dict) -> tuple[dict, list[dict], bool]:
                async with gate:
                    try:
                        items = await extract_unit_async(
                            [chunks[i] for i in unit["chunk_ids"]], diseases, index, call_llm_json,
                            context=" > ".join(unit["path"]),
                        )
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
            status = "invalid" if "error" in item else ("unresolved" if "unresolved" in item else "candidate")
            candidate = {"status": status, "source": {
                "document_id": document_id, "title": title, "chunk_id": chunk.id, "section_title": chunk.title,
                "original_page": chunk.original_page, "disease_id": item.pop("disease_id", None),
            }, **item}
            ident = candidate_id(candidate)
            # Candidate hợp lệ mặc định được nhận; người duyệt đổi mục sai thành "rejected"
            candidates[ident] = {**candidate, "id": ident, "decision": "approved" if status == "candidate" else "pending"}

    asyncio.run(process_units())
    return {
        "schema_version": SCHEMA_VERSION, "values_version": values.version, "model": llm.model_id,
        "book": {"document_id": document_id, "title": title, **source_ref},
        "units": len(units), "failed_units": sorted(failed), "reviewer": "",
        "elapsed_seconds": round(monotonic() - elapsed, 1), "llm_stats": dict(llm.stats),
        "candidates": sorted(candidates.values(), key=lambda c: (c["source"]["original_page"], c["source"]["chunk_id"], c["status"])),
    }
