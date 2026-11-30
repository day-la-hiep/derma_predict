
import json
import os
import tempfile
from collections.abc import Iterable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

from derma_shared.minio_client import MinioClient


def content_type_for(name: str) -> str:
    if name.endswith(".json"):
        return "application/json"
    if name.endswith(".jsonl"):
        return "application/x-ndjson"
    if name.endswith(".png"):
        return "image/png"
    if name.endswith(".pdf"):
        return "application/pdf"
    if name.endswith(".yaml"):
        return "application/yaml"
    if name.endswith((".log", ".txt")):
        return "text/plain; charset=utf-8"
    return "application/octet-stream"


class FileStoreService:
    def __init__(self, minio: MinioClient, bucket: str, prefix: str = "") -> None:
        self._minio, self.bucket, self.prefix = minio, bucket, prefix

    def scoped(self, prefix: str) -> "FileStoreService":
        """View con dưới `prefix` (tương đối với view hiện tại)."""
        return FileStoreService(self._minio, self.bucket, self.key(prefix))

    def ensure_bucket(self) -> None:
        self._minio.ensure_bucket(self.bucket)

    def key(self, name: str) -> str:
        return self.prefix + name

    def presigned_get_url(self, name: str, expires: timedelta) -> str | None:
        """URL ký sẵn để trình duyệt tải thẳng từ MinIO; None khi file không tồn tại."""
        if self.size(name) is None:
            return None
        return self._minio.presigned_get_url(self.bucket, self.key(name), expires)

    # ---- bytes / file ----
    def size(self, name: str) -> int | None:
        return self._minio.size(self.bucket, self.key(name))

    def exists(self, name: str) -> bool:
        return self.size(name) is not None

    def get_bytes(self, name: str) -> bytes | None:
        return self._minio.get_bytes(self.bucket, self.key(name))

    def put_bytes(self, name: str, data: bytes, content_type: str | None = None) -> None:
        self._minio.put_bytes(self.bucket, self.key(name), data, content_type or content_type_for(name))

    def put_file(self, name: str, path: Path, content_type: str | None = None) -> None:
        self._minio.put_file(self.bucket, self.key(name), path, content_type or content_type_for(name))

    def delete(self, name: str) -> None:
        self._minio.delete(self.bucket, self.key(name))

    def delete_prefix(self, prefix: str = "") -> None:
        self._minio.delete_prefix(self.bucket, self.key(prefix))

    def local_copy(self, name: str, dest: Path) -> Path:
        """Bản sao trên đĩa của `name` cho công cụ cần file thật"""
        size = self.size(name)
        if size is None:
            raise FileNotFoundError(name)
        if not dest.exists() or dest.stat().st_size != size:
            dest.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".", suffix=".part")
            os.close(fd)
            tmp = Path(tmp_name)
            try:
                self._minio.download(self.bucket, self.key(name), tmp)
                tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
        return dest

    # ---- text / JSON / JSONL ----
    def get_text(self, name: str) -> str | None:
        content = self.get_bytes(name)
        return None if content is None else content.decode("utf-8")

    def put_text(self, name: str, text: str) -> None:
        self.put_bytes(name, text.encode("utf-8"))

    def read_json(self, name: str, default: Any = None) -> Any:
        content = self.get_bytes(name)
        return default if content is None else json.loads(content.decode("utf-8"))

    def write_json(self, name: str, data: Any) -> None:
        self.put_text(name, json.dumps(data, ensure_ascii=False, indent=1))

    def iter_jsonl(self, name: str) -> Iterator[dict[str, Any]]:
        content = self.get_bytes(name)
        if content is None:
            return
        for line in content.decode("utf-8").splitlines():
            line = line.strip()
            if line:
                yield json.loads(line)

    def read_jsonl(self, name: str) -> list[dict[str, Any]]:
        return list(self.iter_jsonl(name))

    def write_jsonl(self, name: str, rows: Iterable[dict[str, Any]]) -> None:
        self.put_text(name, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
