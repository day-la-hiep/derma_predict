import asyncio
import json
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from pydantic import ValidationError

from app.dto.base.document import NewDocument
from app.dto.api import (
    ChunkListOutput,
    ChunkOutput,
    DocumentOutput,
    DocumentSettings,
    DocumentSummary,
    FigureListOutput,
    FigureOutput,
    FileDto,
    OutlineOutput,
    SourcePageOutput,
    StageOutput,
    TocOutput,
    TocUpdate,
)
from derma_shared.errors import ConflictError, InvalidError, NotFoundError
from app.models.document_profile import Profile
from app.models.document_stage import STAGES, get_blocking_deps
from app.repositories.document_repository import DocumentRepository
from app.services.document_chunk_index import DocumentChunkIndex
from app.pipeline.document_ingest.stages import StageError
from app.pipeline.document_ingest.stages.step2_toc import parse_outline
from app.pipeline.document_ingest.textutil import sha

logger = logging.getLogger(__name__)

_PDF_MAGIC = b"%PDF"
MAX_PDF_BYTES = 500 * 1024 * 1024
PAGE_IMAGE_DPI = 80
OUTLINE_FILE = "outline.md"
MAX_OUTLINE_BYTES = 2 * 1024 * 1024
PAGE_IMAGE_KEY = "page_img/p{page}.png"


def get_page_slice(items: list[dict[str, Any]], page: int, page_size: int) -> list[dict[str, Any]]:
    start = (max(page, 1) - 1) * page_size
    return items[start : start + page_size]


def read_profile(repo: DocumentRepository, document_id: str) -> Profile:
    """Đọc cài đặt của tài liệu (`documents.profile`); thiếu hoặc sai thì báo lỗi hiển thị cho người dùng."""
    try:
        profile = repo.get_profile(document_id)
    except ValidationError as exc:
        raise InvalidError(f"Cài đặt của tài liệu bị lỗi: {exc}") from exc
    if profile is None:
        raise InvalidError("Cài đặt của tài liệu bị lỗi: tài liệu chưa có cài đặt")
    return profile


def get_temp_root() -> Path:
    """Thư mục tạm cho `get_local_pdf()` (bản sao PDF để pypdf/Mistral OCR đọc, dùng xuyên suốt 1 lần chạy bước)."""
    p = Path(tempfile.gettempdir()) / "document_ingest_tmp"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_local_pdf(repo: DocumentRepository, document_id: str) -> Path:
    """Bản sao tạm của `source.pdf` trên đĩa, dùng lại khi cùng kích thước"""
    try:
        return repo.files_for(document_id).local_copy("source.pdf", get_temp_root() / document_id / "source.pdf")
    except FileNotFoundError as exc:
        raise FileNotFoundError("Không tìm thấy file PDF của tài liệu.") from exc


class DocumentService:
    def __init__(self, repository: DocumentRepository, chunks: DocumentChunkIndex) -> None:
        self.repo, self.chunks = repository, chunks
        repository.files.ensure_bucket()

    # ---- tài liệu ----
    def ensure_idle(self, document_id: str, action: str) -> None:
        if self.repo.get_running_stage(document_id) is not None:
            raise ConflictError(f"Tài liệu đang được xử lý — hãy chờ xong hoặc dừng trước khi {action}.")

    def fail_orphaned_runs(self) -> int:
        """Bước ghi `running` nhưng không còn tiến trình nào chạy nó -> failed"""
        return self.repo.fail_running_stages("Tiến trình xử lý đã dừng bất thường (xem nhật ký).")

    @staticmethod
    def build_stage_outputs(detail: dict[str, Any]) -> list[StageOutput]:
        """Trạng thái từng bước xử lý của tài liệu (dữ liệu DB ghép với hằng `STAGES`) cho API admin."""
        stage_states = detail["stages"]
        outputs: list[StageOutput] = []
        for stage in STAGES:
            stage_state = stage_states[stage["id"]]
            progress = stage_state.get("progress")
            outputs.append(
                StageOutput(
                    stage_id=stage["id"],
                    title=stage["title"],
                    deps=stage["deps"],
                    uses_llm=stage["llm"],
                    state=stage_state.get("state", "not_started"),
                    started_at=stage_state.get("started_at"),
                    finished_at=stage_state.get("finished_at"),
                    approved_at=stage_state.get("approved_at"),
                    progress=progress if isinstance(progress, dict) else None,
                    summary=stage_state.get("summary") or None,
                    error=stage_state.get("error"),
                    options=stage_state.get("options") or {},
                    blocked_by=get_blocking_deps(stage["id"], stage_states),
                )
            )
        return outputs

    def list_documents(self) -> list[DocumentSummary]:
        summaries: list[DocumentSummary] = []
        for document_id in self.repo.list_ids():
            detail = self.repo.get_detail(document_id)
            stage_states = {stage_id: state.get("state", "not_started") for stage_id, state in detail["stages"].items()}
            summaries.append(
                DocumentSummary(
                    id=document_id,
                    title=detail.get("title", document_id),
                    created_at=detail.get("created_at"),
                    # chỉ đọc số trang đã cache, không tải PDF về để đếm
                    pdf_pages=detail.get("pdf_pages") or None,
                    file_size=(detail.get("source_file") or {}).get("size"),
                    states=stage_states,
                )
            )
        return summaries

    def pdf_pages(self, document_id: str) -> int | None:
        cached = self.repo.get_pdf_pages(document_id)
        if cached:
            return int(cached)
        try:
            page_count = self.count_pdf_pages(get_local_pdf(self.repo, document_id))
        except FileNotFoundError:
            return None
        if page_count is None:
            return None
        self.repo.update_meta(document_id, pdf_pages=page_count)
        return page_count

    def get_document(self, document_id: str) -> DocumentOutput:
        detail = self.repo.get_detail(document_id)
        if not detail:
            raise NotFoundError(document_id)
        source = detail.get("source_file")
        stages = self.build_stage_outputs(detail)
        running_stage = None
        for stage in stages:
            if stage.state == "running":
                running_stage = stage.stage_id
                break
        return DocumentOutput(
            id=document_id,
            title=detail.get("title", document_id),
            created_at=detail.get("created_at"),
            source_file=FileDto.model_validate(source) if source else None,
            pdf_pages=self.pdf_pages(document_id) if source else None,
            stages=stages,
            running_stage=running_stage,
        )

    async def create_document(
        self,
        upload: UploadFile,
        title: str,
    ) -> DocumentOutput:
        try:
            draft = NewDocument.model_validate({"title": title})
        except ValidationError as exc:
            raise InvalidError(exc.errors()[0]["msg"].removeprefix("Value error, ")) from exc
        head = await upload.read(4)
        if head != _PDF_MAGIC:
            raise InvalidError("File tải lên không phải là PDF.")
        tmp_dir = Path(tempfile.mkdtemp(prefix="toc_upload_"))
        try:
            pdf_path = tmp_dir / "source.pdf"
            await self.save_upload(upload, head, pdf_path)  # chỉ kiểm tra giới hạn; kích thước ghi vào `files` khi tạo
            page_count = await asyncio.to_thread(self.count_pdf_pages, pdf_path)
            document_id = await asyncio.to_thread(
                self.repo.create,
                draft.title,
                {"pdf_pages": page_count},
                Profile(document_id=""),
                {"source.pdf": pdf_path},
                None,
                upload.filename or "",
            )
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        return self.get_document(document_id)

    @staticmethod
    async def save_upload(upload: UploadFile, head: bytes, dest: Path) -> int:
        """Ghi upload ra `dest` (đã đọc sẵn `head`), trả về số byte; quá giới hạn thì báo lỗi."""
        size = len(head)
        with dest.open("wb") as pdf_file:
            pdf_file.write(head)
            while True:
                chunk = await upload.read(1 << 20)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_PDF_BYTES:
                    raise InvalidError(f"File PDF quá lớn (tối đa {MAX_PDF_BYTES >> 20} MB).")
                await asyncio.to_thread(pdf_file.write, chunk)
        return size

    @staticmethod
    def count_pdf_pages(path: Path) -> int | None:
        try:
            from pypdf import PdfReader

            return len(PdfReader(str(path)).pages)
        except Exception:
            logger.warning("Không đếm được số trang của %s", path, exc_info=True)
            return None

    def delete_document(self, document_id: str) -> None:
        self.ensure_idle(document_id, "xóa")
        self.delete_data(document_id)

    def page_image(self, document_id: str, page: int) -> bytes:
        """PNG của một trang PDF để đối chiếu mục lục/định vị bằng mắt. Vẽ lần đầu rồi lưu vào MinIO (`page_img/`)."""
        files = self.repo.files_for(document_id)
        total = self.pdf_pages(document_id)
        if (
            not files.exists("source.pdf")
            or total is None
            or not 1 <= page <= total
        ):
            raise NotFoundError(f"page {page}")
        name = PAGE_IMAGE_KEY.format(page=page)
        cached = files.get_bytes(name)
        if cached is not None:
            return cached
        with tempfile.TemporaryDirectory(prefix="toc_page_") as tmp_dir:
            output_base = Path(tmp_dir) / "page"
            try:
                subprocess.run(
                    ["pdftoppm", "-f", str(page), "-l", str(page), "-r", str(PAGE_IMAGE_DPI), "-png", "-singlefile",
                     str(get_local_pdf(self.repo, document_id)), str(output_base)],
                    check=True, capture_output=True, timeout=120,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise InvalidError(f"Không hiển thị được hình ảnh trang {page}: {exc}") from exc
            image_bytes = output_base.with_suffix(".png").read_bytes()
        files.put_bytes(name, image_bytes)
        return image_bytes

    def get_toc(self, document_id: str) -> TocOutput:
        toc = self.repo.files_for(document_id).read_json("toc.json")
        if toc is None:
            raise NotFoundError("toc.json")
        # `toc.json` giữ khoá lưu trữ cũ; đổi sang tên wire ở đây thay vì sửa dữ liệu đã có
        entries: list[dict[str, Any]] = []
        for stored in toc.get("entries", []):
            entry = {key: value for key, value in stored.items() if key not in ("printed_page", "pdf_page")}
            entry["page_printed"] = stored.get("printed_page")
            entry["page"] = stored.get("pdf_page")
            entries.append(entry)
        return TocOutput.model_validate({**toc, "entries": entries})

    def get_outline(self, document_id: str) -> OutlineOutput:
        text = self.repo.files_for(document_id).get_text(OUTLINE_FILE)
        if text is None:
            raise NotFoundError(OUTLINE_FILE)
        return OutlineOutput(text=text, entries=len(parse_outline(text)))

    def save_outline(self, document_id: str, data: bytes) -> OutlineOutput:
        """Kiểm định dạng rồi lưu outline; caller chạy lại bước `toc` để neo."""
        if not self.repo.exists(document_id):
            raise NotFoundError(document_id)
        if len(data) > MAX_OUTLINE_BYTES:
            raise InvalidError("File outline quá lớn (tối đa 2 MB).")
        try:
            text = data.decode("utf-8")
            entries = parse_outline(text)
        except UnicodeDecodeError as exc:
            raise InvalidError("File outline phải là văn bản UTF-8.") from exc
        except StageError as exc:
            raise InvalidError(str(exc)) from exc
        self.repo.files_for(document_id).put_text(OUTLINE_FILE, text)
        return OutlineOutput(text=text, entries=len(entries))

    def update_toc(self, document_id: str, body: TocUpdate) -> None:
        """Lưu chỉnh sửa mục lục của người duyệt vào override (bảng `document_overrides`, stage `toc`). Caller áp lại bước `toc` sau đó."""
        files = self.repo.files_for(document_id)
        if not body.model_dump(exclude_defaults=True):
            raise InvalidError("Không có thay đổi nào để lưu.")
        auto_toc = files.read_json("toc.auto.json")
        if auto_toc is None:
            raise ConflictError("Hãy làm bước Mục lục trước.")
        if auto_toc.get("pages_source") == "outline":
            raise ConflictError("Mục lục lấy từ outline: hãy sửa file outline rồi upload lại.")

        override = self.repo.overrides.get(document_id, "toc")
        added_entries = list(override.get("_added") or [])
        known_ids = {entry["id"] for entry in auto_toc["entries"]}
        known_ids |= {entry["id"] for entry in added_entries}

        apply_toc_edits(override, added_entries, body, known_ids)
        added_entries = apply_toc_deletions(override, added_entries, body.deleted, known_ids)
        for new_entry in body.added:
            if new_entry.after_id is not None and new_entry.after_id not in known_ids:
                raise NotFoundError(new_entry.after_id)
            entry_id = "x" + sha(new_entry.title, str(len(added_entries)), json.dumps(sorted(known_ids)))[:6]
            added_entries.append({
                "id": entry_id, "title": new_entry.title.strip(), "level": new_entry.level,
                "printed_page": new_entry.page_printed, "after": new_entry.after_id,
            })
        override["_added"] = added_entries
        if body.offset is not None:
            override["_offset"] = body.offset
        self.repo.overrides.write(document_id, "toc", override)

    def list_figures(self, document_id: str, q: str, page: int, page_size: int) -> FigureListOutput:
        figures = self.repo.files_for(document_id).read_json("figures.json", []) or []
        query = q.strip().lower()
        matching: list[dict[str, Any]] = []
        for figure in figures:
            caption = (figure.get("caption") or "").lower()
            if not query or query in caption or query == str(figure["page"]):
                matching.append(figure)
        return FigureListOutput(
            items=[FigureOutput.model_validate(figure) for figure in get_page_slice(matching, page, page_size)],
            total=len(matching),
            page=page,
            page_size=page_size,
        )

    def figure_image(self, document_id: str, figure_id: str) -> bytes:
        files = self.repo.files_for(document_id)
        for figure in files.read_json("figures.json", []) or []:
            if figure["figure_id"] != figure_id:
                continue
            image_bytes = files.get_bytes(f"figures/{figure['image_file']['file_name']}")
            if image_bytes is not None:
                return image_bytes
            break
        raise NotFoundError(figure_id)

    def list_chunks(self, document_id: str, q: str, node: str, only_review: bool, page: int, page_size: int) -> ChunkListOutput:
        files = self.repo.files_for(document_id)
        chunks = files.read_jsonl("chunks.jsonl")
        review_reasons = {row["id"]: row["reason"] for row in files.read_json("review/chunks.json", []) or []}
        toc_entries = (files.read_json("toc.json") or {}).get("entries", [])

        path_prefix: list[str] | None = None
        if node:
            entry_by_id = {entry["id"]: entry for entry in toc_entries}
            if node not in entry_by_id:
                raise NotFoundError(node)
            path_prefix = entry_by_id[node]["path"]

        query = q.strip().lower()
        matching: list[dict[str, Any]] = []
        for chunk in chunks:
            if path_prefix is not None and chunk["toc_path"][: len(path_prefix)] != path_prefix:
                continue
            if query and query not in chunk["text"].lower() and not any(query in heading.lower() for heading in chunk["toc_path"]):
                continue
            if only_review and chunk["chunk_id"] not in review_reasons:
                continue
            matching.append(chunk)

        items: list[ChunkOutput] = []
        for chunk in get_page_slice(matching, page, page_size):
            items.append(ChunkOutput.model_validate({**chunk, "review_reason": review_reasons.get(chunk["chunk_id"])}))
        return ChunkListOutput(
            items=items,
            total=len(matching),
            page=page,
            page_size=page_size,
            counts={
                "all": len(chunks),
                "review": len(review_reasons),
                "tokens": sum(chunk["tokens"] for chunk in chunks),
                "per_node": count_chunks(chunks, toc_entries),
            },
        )

    def delete_data(self, document_id: str) -> None:
        """Xoá tài liệu: mọi đối tượng trong MinIO + các đoạn đã lưu trong Qdrant."""
        self.chunks.delete_chunks(document_id)
        self.repo.delete(document_id)
        shutil.rmtree(get_temp_root() / document_id, ignore_errors=True)

    # ---- cài đặt, nhật ký, trang nguồn, xuất chunk ----
    def get_settings(self, document_id: str) -> DocumentSettings:
        return DocumentSettings(title=self.repo.get_title(document_id))

    def update_settings(self, document_id: str, body: DocumentSettings) -> DocumentSettings:
        self.ensure_idle(document_id, "đổi cài đặt")
        self.repo.update_meta(document_id, title=body.title.strip())
        return self.get_settings(document_id)

    def get_page(self, document_id: str, page: int) -> SourcePageOutput:
        for source_page in self.repo.files_for(document_id).iter_jsonl("pages.jsonl"):
            if source_page["page"] == page:
                return SourcePageOutput.model_validate(source_page)
        raise NotFoundError(f"page {page}")

    def export_chunks(self, document_id: str) -> bytes:
        chunks_bytes = self.repo.files_for(document_id).get_bytes("chunks.jsonl")
        if chunks_bytes is None:
            raise NotFoundError("chunks.jsonl")
        return chunks_bytes


def apply_toc_edits(override: dict[str, Any], added_entries: list[dict[str, Any]], body: TocUpdate, known_ids: set[str]) -> None:
    for item in body.items:
        if item.id not in known_ids:
            raise NotFoundError(item.id)
        edit = dict(override.get(item.id) or {})
        if item.title is not None:
            if not item.title.strip():
                raise InvalidError("Tên mục không được để trống.")
            edit["title"] = item.title.strip()
        if item.level is not None:
            edit["level"] = item.level
        if item.page_printed is not None:
            edit["printed_page"] = item.page_printed
        if item.clear_page:
            edit["printed_page"] = None
        override[item.id] = edit

        # mục thêm tay sửa thẳng vào bản ghi của nó
        for added in added_entries:
            if added["id"] != item.id:
                continue
            for key, value in edit.items():
                if key in {"title", "level", "printed_page"}:
                    added[key] = value


def apply_toc_deletions(override: dict[str, Any], added_entries: list[dict[str, Any]], deleted_ids: list[str],
                        known_ids: set[str]) -> list[dict[str, Any]]:
    for deleted_id in deleted_ids:
        if deleted_id not in known_ids:
            raise NotFoundError(deleted_id)
    added_ids = {entry["id"] for entry in added_entries}
    # mục máy trích bị xoá thì ghi vào `_deleted`; mục thêm tay bị xoá thì bỏ hẳn
    machine_deleted = {deleted_id for deleted_id in deleted_ids if deleted_id not in added_ids}
    override["_deleted"] = sorted(set(override.get("_deleted") or []) | machine_deleted)
    return [entry for entry in added_entries if entry["id"] not in deleted_ids]


def count_chunks(chunks: list[dict[str, Any]], toc_entries: list[dict[str, Any]]) -> dict[str, int]:
    """Số chunk dưới mỗi mục (kể cả mục con) cho cây điều hướng."""
    count_by_path: dict[tuple[str, ...], int] = {}
    for chunk in chunks:
        for depth in range(1, len(chunk["toc_path"]) + 1):
            path = tuple(chunk["toc_path"][:depth])
            count_by_path[path] = count_by_path.get(path, 0) + 1

    per_node: dict[str, int] = {}
    for entry in toc_entries:
        count = count_by_path.get(tuple(entry["path"]), 0)
        if count:
            per_node[entry["id"]] = count
    return per_node
