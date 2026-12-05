from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from derma_shared.errors import NotFoundError
from app.models.document import Document, DocumentOverride, DocumentStage
from app.models.document_profile import Profile
from app.models.document_stage import STAGE_IDS, downstream
from app.models.file import File
from app.repositories.document_override_repository import DocumentOverrideRepository
from app.services.file_store_service import FileStoreService

ROOT_PREFIX = "document/"
_STAGE_TIMES = ("started_at", "finished_at", "approved_at")
SessionFactory = Callable[[], Session]


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat(timespec="seconds")


def parse_datetime(value: Any) -> datetime | None:
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def to_file_dict(row: File | None) -> dict[str, Any] | None:
    """Field của `File` (base) — service dựng entity từ dict này."""
    if row is None:
        return None
    return {"file_name": row.file_name, "storage_key": row.storage_key, "content_type": row.content_type,
            "size": row.size, "created_at": to_iso(row.created_at)}


def to_stage_dict(row: DocumentStage) -> dict[str, Any]:
    out: dict[str, Any] = {"id": row.id, "state": row.state}
    for k in ("options", "progress", "summary", "error"):
        if getattr(row, k) is not None:
            out[k] = getattr(row, k)
    for k in _STAGE_TIMES:
        out[k] = to_iso(getattr(row, k))
    return out


class DocumentRepository:
    """Repository tài liệu"""

    def __init__(self, files: FileStoreService, session_factory: SessionFactory) -> None:
        self.files, self._sessions = files, session_factory
        self.overrides = DocumentOverrideRepository(session_factory)

    @contextmanager
    def open_transaction(self) -> Iterator[Session]:
        with self._sessions() as s, s.begin():
            yield s

    def get_document_row(self, s: Session, document_id: str) -> Document:
        row = s.get(Document, document_id)
        if row is None:
            raise NotFoundError(document_id)
        return row

    def files_for(self, document_id: str) -> FileStoreService:
        """`FileStoreService` đã scope về `document/<document_id>/` — dựng lại mỗi lần gọi (không I/O, không cache)."""
        return self.files.scoped(f"{ROOT_PREFIX}{document_id}/")

    @contextmanager
    def lock_document(self, document_id: str) -> Iterator[None]:
        """Khóa ngắn khi nhận job graph để hai request không ghi đè trạng thái nhau."""
        with self.open_transaction() as session:
            ident = session.scalar(select(Document.id).where(Document.id == document_id).with_for_update())
            if ident is None:
                raise NotFoundError(document_id)
            yield

    def list_ids(self) -> list[str]:
        with self._sessions() as s:
            return list(s.scalars(select(Document.id).order_by(Document.id)))

    @contextmanager
    def lock_vocabulary(self) -> Iterator[None]:
        """Tuần tự hóa các thao tác ghi bộ thuật ngữ dùng chung."""
        with self.open_transaction() as session:
            if session.get_bind().dialect.name == "postgresql":
                session.execute(select(func.pg_advisory_xact_lock(14360, 1)))
            yield

    # ---- tài liệu ----
    def exists(self, document_id: str) -> bool:
        with self._sessions() as s:
            return s.get(Document, document_id) is not None

    def get_title(self, document_id: str) -> str:
        with self._sessions() as s:
            b = s.get(Document, document_id)
            return b.title if b is not None else document_id

    def get_pdf_pages(self, document_id: str) -> int | None:
        with self._sessions() as s:
            b = s.get(Document, document_id)
            return b.pdf_pages if b is not None else None

    def get_detail(self, document_id: str) -> dict[str, Any]:
        """Thông tin tài liệu + trạng thái mọi bước trong 1 lần đọc"""
        with self._sessions() as s:
            b = s.get(Document, document_id)
            if b is None:
                return {}
            stages = self.read_stages(s, document_id)
            source_file = to_file_dict(s.get(File, b.source_file_id) if b.source_file_id else None)
            ingested_file = to_file_dict(s.get(File, b.ingested_file_id) if b.ingested_file_id else None)
        return {
            "id": b.id,
            "title": b.title,
            "type": b.type,
            "created_at": to_iso(b.created_at),
            "source_file": source_file,
            "ingested_file": ingested_file,
            "pdf_pages": b.pdf_pages,
            "stages": stages,
        }

    def update_meta(self, document_id: str, **fields: Any) -> None:
        """Sửa cột của tài liệu (`title`, `pdf_pages`...)."""
        with self.open_transaction() as s:
            b = self.get_document_row(s, document_id)
            for k, v in fields.items():
                setattr(b, k, v)

    def get_profile(self, document_id: str) -> Profile | None:
        """Cài đặt xử lý của tài liệu"""
        with self._sessions() as s:
            b = s.get(Document, document_id)
            if b is None or b.profile is None:
                return None
            # `indexing` (ngôn ngữ BM25) đã bỏ nhưng profile cũ trong DB vẫn còn khoá này; Profile cấm khoá lạ
            profile = {key: value for key, value in b.profile.items() if key != "indexing"}
            return Profile.model_validate({**profile, "document_id": document_id})

    def create(
        self,
        title: str,
        extra: dict[str, Any],
        profile: Profile,
        files: dict[str, Path],
        document_id: str | None = None,
        source_file_name: str = "",
    ) -> str:
        """Tạo record tài liệu"""
        uploaded: list[str] = []
        fs: FileStoreService | None = None
        try:
            with self.open_transaction() as s:
                row = Document(title=title or "", **extra)
                if document_id is not None:
                    row.id = document_id
                s.add(row)
                s.flush()  # DB/ORM sinh id ở đây; các dòng sau và file dùng id này
                profile.document_id = row.id
                row.profile = profile.model_dump(mode="json")
                s.add_all(DocumentStage(document_id=row.id, stage_id=sid, state="not_started") for sid in STAGE_IDS)
                fs = self.files_for(row.id)
                for name, path in files.items():
                    fs.put_file(name, path)
                    uploaded.append(name)
                if "source.pdf" in files:
                    src = File(file_name=source_file_name or "source.pdf", storage_key=fs.key("source.pdf"),
                               content_type="application/pdf", size=files["source.pdf"].stat().st_size)
                    s.add(src)
                    s.flush()
                    row.source_file_id = src.id
        except BaseException:
            if fs is not None:
                for name in uploaded:
                    fs.delete(name)
            raise
        return row.id

    def delete(self, document_id: str) -> None:
        """Xoá bản ghi"""
        with self.open_transaction() as s:
            b = s.get(Document, document_id)
            file_ids: list[str] = []
            if b:
                file_ids = [file_id for file_id in (b.source_file_id, b.ingested_file_id) if file_id]
            stage_ids = select(DocumentStage.id).where(DocumentStage.document_id == document_id)
            s.execute(delete(DocumentOverride).where(DocumentOverride.document_stage_id.in_(stage_ids)))
            s.execute(delete(DocumentStage).where(DocumentStage.document_id == document_id))
            s.execute(delete(Document).where(Document.id == document_id))
            if file_ids:
                s.execute(delete(File).where(File.id.in_(file_ids)))
        self.files_for(document_id).delete_prefix()

    # ---- trạng thái các bước ----
    @staticmethod
    def read_stages(s: Session, document_id: str) -> dict[str, Any]:
        stage_rows = s.scalars(select(DocumentStage).where(DocumentStage.document_id == document_id))
        saved = {row.stage_id: to_stage_dict(row) for row in stage_rows}
        # bước chưa từng chạy không có dòng trong DB
        return {stage_id: saved.get(stage_id, {"state": "not_started"}) for stage_id in STAGE_IDS}

    def status(self, document_id: str) -> dict[str, Any]:
        with self._sessions() as s:
            return {"stages": self.read_stages(s, document_id)}

    def get_running_stage(self, document_id: str) -> str | None:
        with self._sessions() as s:
            return s.scalars(
                select(DocumentStage.stage_id).where(DocumentStage.document_id == document_id, DocumentStage.state == "running")
            ).first()

    def fail_running_stages(self, error: str) -> int:
        """Đánh dấu failed mọi bước đang `running` của mọi tài liệu; trả về số bước."""
        with self.open_transaction() as s:
            rows = list(s.scalars(select(DocumentStage).where(DocumentStage.state == "running").with_for_update()))
            for row in rows:
                row.state, row.finished_at, row.error = "failed", parse_datetime(now_iso()), error
            return len(rows)

    def set_ingested_file(self, document_id: str, name: str, content_type: str) -> None:
        """Ghi/ cập nhật dòng `files` cho kết quả bước ingest (`pages.jsonl`) và gắn vào `documents.ingested_file_id`."""
        fs = self.files_for(document_id)
        key, size = fs.key(name), fs.size(name)
        with self.open_transaction() as s:
            b = self.get_document_row(s, document_id)
            row = s.scalar(select(File).where(File.storage_key == key))
            if row is None:
                row = File(file_name=name, storage_key=key, content_type=content_type, size=size)
                s.add(row)
                s.flush()
            else:
                row.size = size
            b.ingested_file_id = row.id

    def update_stage(self, document_id: str, stage_id: str, **fields: Any) -> dict[str, Any]:
        with self.open_transaction() as s:
            row = s.scalars(
                select(DocumentStage)
                .where(DocumentStage.document_id == document_id, DocumentStage.stage_id == stage_id)
            ).first()
            if row is None:
                self.get_document_row(s, document_id)
                row = DocumentStage(document_id=document_id, stage_id=stage_id, state="not_started")
                s.add(row)
            for k, v in fields.items():
                setattr(row, k, parse_datetime(v) if k in _STAGE_TIMES else v)
            s.flush()
            return to_stage_dict(row)

    def mark_stale(self, document_id: str, stage_id: str) -> list[str]:
        """Đánh dấu stale các bước hạ nguồn đã có kết quả (gọi khi `stage_id` chạy lại)."""
        marked: list[str] = []
        with self.open_transaction() as s:
            rows = s.scalars(
                select(DocumentStage)
                .where(DocumentStage.document_id == document_id, DocumentStage.stage_id.in_(downstream(stage_id)))
                .with_for_update()
            )
            for row in rows:
                if row.state in {"pending_review", "approved", "failed", "cancelled"}:
                    row.state = "stale"
                    marked.append(row.stage_id)
        return marked
