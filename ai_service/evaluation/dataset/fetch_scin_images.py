import argparse
import hashlib
import json
import logging
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from evaluation.dataset.paths import SCIN_DIR, SCIN_IMAGE_BASE, SOURCE_INFO, STEP3_SELECTED, read_jsonl

logger = logging.getLogger(__name__)

# Tách khỏi pipeline (pipeline chỉ đọc nguồn): tải một lần ảnh của các ca bộ A đã chọn, chạy lại thì bỏ qua ảnh đã có.
IMAGES_MANIFEST = SCIN_DIR / "images_manifest.json"
PNG_MAGIC = b"\x89PNG"
JPEG_MAGIC = b"\xff\xd8\xff"
DOWNLOAD_WORKERS = 4
# User-Agent chung: không gửi thông tin người dùng ra ngoài
USER_AGENT = "Mozilla/5.0 (evaluation dataset fetch)"


def get_image_paths() -> list[str]:
    cases = [c for c in read_jsonl(STEP3_SELECTED) if c["set"] == "A"]
    return sorted({p for c in cases for p in c["images"]})


def download_image(rel_path: str) -> dict[str, Any]:
    target = SCIN_DIR / rel_path
    url = SCIN_IMAGE_BASE + rel_path
    if not target.exists():
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60) as resp:
                data = resp.read()
        except OSError as exc:
            logger.warning("tải %s lỗi: %s", url, exc)
            return {"file": rel_path, "url": url, "status": "failed", "error": str(exc)}
        # bucket trả HTML / XML lỗi với mã 200 thì không được lưu thành ảnh
        if not data.startswith((PNG_MAGIC, JPEG_MAGIC)):
            logger.warning("%s không phải ảnh (%d byte), bỏ", url, len(data))
            return {"file": rel_path, "url": url, "status": "failed", "error": "not an image"}
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    data = target.read_bytes()
    return {"file": rel_path, "url": url, "status": "ok", "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def run() -> None:
    paths = get_image_paths()
    with ThreadPoolExecutor(DOWNLOAD_WORKERS) as pool:
        items = list(pool.map(download_image, paths))
    ok = [i for i in items if i["status"] == "ok"]
    IMAGES_MANIFEST.write_text(json.dumps({
        "source": SOURCE_INFO["scin"], "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "scope": "ảnh của các ca bộ A trong 03_selected.jsonl", "total": len(items), "ok": len(ok), "items": items,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("ảnh SCIN: %d / %d ok, %.1f MB", len(ok), len(items), sum(i["size_bytes"] for i in ok) / 1e6)


def main() -> None:
    argparse.ArgumentParser(description="Tải ảnh SCIN cho các ca bộ A đã chọn (bước 3) về tmp/skincare_dataset/SCIN/").parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run()


if __name__ == "__main__":
    main()
