"""Chạy từng bước của pipeline `document_ingest`: đọc/ghi file, gọi hàm thuần trong `pipeline/`."""

import asyncio
import logging
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from app.infra.embedding_client import EmbeddingClient
from app.infra.llm_client import LLMClient
from app.infra.mistral_ocr_client import MistralOcrClient
from app.config.settings import settings
from app.models.document_profile import Profile
from app.models.document_stage import STAGE_BY_ID
from app.services.document_service import DocumentService, get_local_pdf, read_profile
from app.services.file_store_service import FileStoreService
from app.pipeline.document_ingest import mapping
from app.pipeline.document_ingest.types import OcrBlock, PageRow, TocAuto, TocDoc
from app.pipeline.document_ingest.stages import (
    StageCancelled,
    StageError,
    step1_ingest,
    step2_toc,
    step3_chunks,
    step4_index,
)

logger = logging.getLogger(__name__)


@dataclass
class StageRunState:
    """Trạng thái một lần chạy bước (do service giữ; pipeline không biết)."""

    document_id: str
    stage_id: str
    options: dict[str, Any]
    profile: Profile
    files: FileStoreService  # đã scope về document/<document_id>/
    llm: LLMClient | None
    progress: Callable[[int, int, str], None]  # ném StageCancelled khi người dùng bấm Dừng
    log: Callable[[str], None]
    get_pdf: Callable[[], Path]  # bản sao PDF trên đĩa, chỉ tải khi stage cần



def _save_figures(files: FileStoreService, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ghi ảnh hình minh hoạ ra `figures/` rồi thay bytes bằng `image_key` để part JSON vẫn serialize được."""
    per_page: Counter[int] = Counter()
    for blk in blocks:
        png = blk.pop("image_png", None)
        if blk["label"] != "figure" or png is None:
            continue
        per_page[blk["page"]] += 1
        blk["image_key"] = f"figures/p{blk['page']:05d}_{per_page[blk['page']]:02d}.png"
        files.put_bytes(blk["image_key"], png, "image/png")
    return blocks


class DocumentStageRunner:
    def __init__(self, documents: DocumentService, *, embedding: EmbeddingClient | None = None) -> None:
        self.documents, self._repo = documents, documents.repo
        self._embedding = embedding
        self._ocr = MistralOcrClient()

    # ---- trạng thái + phụ thuộc của một lần chạy bước ----
    def make_state(self, document_id: str, stage_id: str, options: dict[str, Any], llm: LLMClient | None = None,
                  cancel: threading.Event | None = None) -> StageRunState:
        profile = read_profile(self._repo, document_id)
        use_llm = STAGE_BY_ID[stage_id]["llm"] and profile.llm.enabled
        if use_llm and llm is None:
            llm = LLMClient(profile.llm.model, cache=self._repo.files.scoped("_cache/llm/"))
        return StageRunState(
            document_id=document_id, stage_id=stage_id, options=options, profile=profile,
            files=self._repo.files_for(document_id), llm=llm if use_llm else None,
            get_pdf=partial(get_local_pdf, self._repo, document_id),
            progress=self._make_progress(document_id, stage_id, cancel or threading.Event()),
            log=lambda message: logger.info("[%s/%s] %s", document_id, stage_id, message),
        )

    def _make_progress(self, document_id: str, stage_id: str, cancel: threading.Event) -> Callable[[int, int, str], None]:
        """Callback tiến độ của bước: kiểm tra Dừng, rồi ghi DB (giới hạn ~2 lần/giây)."""
        lock, last_write = threading.Lock(), [0.0]

        def progress(done: int, total: int, message: str = "") -> None:
            if cancel.is_set():
                raise StageCancelled()
            with lock:
                now = time.monotonic()
                if done < total and now - last_write[0] < 0.5:
                    return
                last_write[0] = now
            self._repo.update_stage(document_id, stage_id, progress={"done": done, "total": total, "message": message})

        return progress

    @staticmethod
    def _need_llm(run: StageRunState) -> LLMClient:
        if run.llm is None:
            raise StageError("Bước này cần LLM nhưng profile đặt llm.enabled=false")
        return run.llm

    def _make_convert(self, run: StageRunState, pdf: Path) -> step1_ingest.Convert:
        files = run.files
        if not settings.MISTRAL_API_KEY:
            raise StageError("Chưa cấu hình MISTRAL_API_KEY (knowledge_service/.env).")
        # tên thư mục `docling_parts/` là tên cũ, giữ để dùng lại checkpoint đã có (kể cả do script batch ghi)
        key = f"engine=mistral;model={settings.MISTRAL_OCR_MODEL}"
        if files.get_text("docling_parts/key.txt") not in (None, key):
            files.delete_prefix("docling_parts/")  # đổi model: kết quả cũ không dùng lại được
            files.delete_prefix("figures/")
        files.put_text("docling_parts/key.txt", key)

        def read_part(part: str) -> list[dict[str, Any]] | None:
            return files.read_json(part, []) if files.exists(part) else None

        def save_part(part: str, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
            blocks = _save_figures(files, blocks)
            files.write_json(part, blocks)
            return blocks

        async def convert(first: int, last: int) -> list[OcrBlock]:
            part = f"docling_parts/part_{first:05d}_{last:05d}.json"
            blocks = await asyncio.to_thread(read_part, part)  # đã đọc ở lần chạy trước (dừng/làm lại không mất)
            if blocks is None:
                blocks = await asyncio.to_thread(save_part, part, await self._ocr.convert_pages(pdf, first, last))
            return [OcrBlock.model_validate(b) for b in blocks]

        return convert

    async def run_ingest(self, run: StageRunState) -> dict[str, Any]:
        files, ext = run.files, run.profile.extraction
        if not files.exists("source.pdf"):
            raise StageError("Không tìm thấy file PDF của sách.")
        pdf = await asyncio.to_thread(run.get_pdf)
        rows, figures, summary = await step1_ingest.extract_pages(
            pdf, ext, self._make_convert(run, pdf), document_id=run.document_id, pages_opt=run.options.get("pages"),
            on_progress=run.progress, on_log=run.log,
        )
        files.write_jsonl("pages.jsonl", [r.model_dump() for r in rows])
        files.write_json("figures.json", [
            {**f.model_dump(exclude={"image_key"}),
             "image_file": {"file_name": f.image_key.split("/")[-1], "storage_key": files.key(f.image_key), "content_type": "image/png"}}
            for f in figures
        ])
        return summary

    async def run_toc(self, run: StageRunState) -> dict[str, Any]:
        llm = self._need_llm(run)
        # LLMClient là client đồng bộ: chạy ở thread để không chặn event loop của worker
        auto = await asyncio.to_thread(
            step2_toc.read_toc, run.get_pdf, self._read_pages(run), llm, run.options.get("pages"), run.progress, run.log,
        )
        run.files.write_json("toc.auto.json", auto.model_dump())
        return self.reapply_toc(run)

    @staticmethod
    def _read_pages(run: StageRunState) -> list[PageRow]:
        return [PageRow.model_validate(r) for r in run.files.read_jsonl("pages.jsonl")]

    def _build_toc_file(self, run: StageRunState, rows: list[PageRow], total: int) -> TocDoc:
        """Áp override + tính độ lệch/neo từ `toc.auto.json`, ghi `toc.json` (dùng cho bước Mục lục và Chia đoạn)."""
        raw = run.files.read_json("toc.auto.json", None)
        if raw is None:
            raise StageError("Chưa đọc mục lục — hãy làm bước Mục lục trước.")
        doc = mapping.build_toc(TocAuto.model_validate(raw), self._repo.overrides.get(run.document_id, "toc"), rows, total)
        run.files.write_json("toc.json", doc.model_dump())
        return doc

    def reapply_toc(self, run: StageRunState) -> dict[str, Any]:
        rows = self._read_pages(run)
        has_text = bool(rows) or run.files.exists("source.pdf")
        doc = self._build_toc_file(run, rows, step2_toc.count_pages(rows, run.get_pdf) if has_text else 0)
        summary = step2_toc.summarize_toc(doc)
        if run.llm is not None:
            summary["llm"] = run.llm.stats
        return summary

    def run_chunks(self, run: StageRunState) -> dict[str, Any]:
        files = run.files
        all_rows = self._read_pages(run)
        rows = [r for r in all_rows if not r.noise]
        if not rows:
            raise StageError("Chưa đọc nội dung sách — hãy làm bước Đọc nội dung trước.")
        run.progress(0, 2, "tính lại độ lệch + neo")
        doc = self._build_toc_file(run, all_rows, max(r.page for r in rows))  # dữ liệu trang có thể mới hơn lần duyệt mục lục
        chunks, review, summary = step3_chunks.cut_chunks(
            doc, rows, run.profile.chunking, document_id=run.document_id, document_title=self._repo.get_title(run.document_id),
            figure_pages=[(f["figure_id"], f["page"]) for f in files.read_json("figures.json", []) or []], on_progress=run.progress,
        )
        files.write_jsonl("chunks.jsonl", [c.model_dump() for c in chunks])
        files.write_json("review/chunks.json", review)
        return summary

    async def index_document_chunks(self, document_id: str, on_progress: Callable[[int, int, str], None] = lambda *_: None) -> dict[str, Any]:
        """Embedding + nạp Qdrant từ `chunks.jsonl`; không ghi trạng thái stage nên reindex dùng lại được."""
        files = self._repo.files_for(document_id)
        chunks = files.read_jsonl("chunks.jsonl")
        if not chunks:
            raise StageError("Chưa có đoạn nội dung nào — hãy làm bước Chia đoạn trước.")
        if self._embedding is None:
            raise StageError("Chưa cấu hình công cụ tạo vector (embedding).")
        total = len(chunks) * 2
        extra: dict[str, Any] = {
            "document_title": self._repo.get_title(document_id),
            "source_bucket": files.bucket,
            "source_pdf": files.key("source.pdf"),
        }
        on_progress(0, len(chunks), "chuẩn bị kho tri thức")
        embeddings, dim, model = await step4_index.embed_chunks(chunks, self._embedding, lambda done, _t, msg: on_progress(done, total, msg))
        index = self.documents.chunks
        await asyncio.to_thread(index.ensure_collection, dim)
        await asyncio.to_thread(index.delete_chunks, document_id)  # bỏ các đoạn cũ của tài liệu (đã đổi hoặc không còn)
        batch = step4_index.BATCH
        for i in range(0, len(chunks), batch):
            await asyncio.to_thread(index.upsert_chunks, document_id, chunks[i : i + batch], embeddings[i : i + batch], extra)
            on_progress(len(chunks) + min(i + batch, len(chunks)), total, "lưu vào Qdrant")
        stored = len(chunks)
        info = {"collection": self.documents.chunks.collection, "points": stored, "embedding_model": model, "dimension": dim,
                "indexed_at": datetime.now(UTC).isoformat(timespec="seconds")}
        files.write_json("index.json", info)
        return {"points": stored, "collection": info["collection"], "embedding_model": model, "dimension": dim}
