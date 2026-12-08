# OCR cả sách qua Mistral Batch API (rẻ 50%), ghi kết quả thành checkpoint `docling_parts/` (tên cũ) của bước "Đọc nội dung";
# sau đó bấm Chạy trên UI thì stage đọc lại checkpoint, không gọi API nữa.
#   uv run python -m app.scripts.mistral_batch_ocr submit <document_id>...
#   uv run python -m app.scripts.mistral_batch_ocr collect <document_id>...
import argparse
import io
import json
import logging
import tempfile
from datetime import date
from pathlib import Path

import httpx
from pypdf import PdfReader, PdfWriter

from app.controller.deps import get_document_service
from app.config.settings import settings
from app.infra.mistral_ocr_client import API, OCR_OPTIONS, build_page_blocks
from app.services.document_service import get_local_pdf, read_profile
from app.services.document_stage_runner import save_figures

logger = logging.getLogger("mistral_batch_ocr")
STATE = "mistral_batch.json"
MAX_PAGES = 1000
HEADERS = {"Authorization": f"Bearer {settings.MISTRAL_API_KEY}"}


def upload_file(name: str, data: bytes, purpose: str) -> str:
    resp = httpx.post(f"{API}/files", headers=HEADERS, files={"file": (name, data)}, data={"purpose": purpose}, timeout=1800)
    resp.raise_for_status()
    return resp.json()["id"]


def submit(document_id: str) -> None:
    service = get_document_service()
    repo = service.repo
    files = repo.files_for(document_id)
    step = read_profile(repo, document_id).extraction.chunk_pages
    pdf = get_local_pdf(repo, document_id)
    reader = PdfReader(str(pdf))
    total = len(reader.pages)
    # Mistral nhận tối đa 1000 trang/file: sách dài tách thành nhiều file, mỗi file chứa trọn các đợt `step` trang
    span = step * (MAX_PAGES // step)
    lines: list[str] = []
    for start in range(1, total + 1, span):
        end = min(start + span - 1, total)
        writer = PdfWriter()
        for n in range(start, end + 1):
            writer.add_page(reader.pages[n - 1])
        buf = io.BytesIO()
        writer.write(buf)
        file_id = upload_file(f"source_{start:05d}.pdf", buf.getvalue(), "ocr")
        # mỗi dòng là một khoảng trang trùng với cách runner chia đợt, để tên part khớp checkpoint
        lines += [json.dumps({"custom_id": f"{a}-{min(a + step - 1, end)}", "body": {
            "document": {"type": "file", "file_id": file_id}, "pages": list(range(a - start, min(a + step - 1, end) - start + 1)), **OCR_OPTIONS}})
            for a in range(start, end + 1, step)]
    batch_file = upload_file("batch.jsonl", "\n".join(lines).encode(), "batch")
    resp = httpx.post(f"{API}/batch/jobs", headers=HEADERS, timeout=60, json={
        "input_files": [batch_file], "model": settings.MISTRAL_OCR_MODEL, "endpoint": "/v1/ocr", "metadata": {"document_id": document_id}})
    resp.raise_for_status()
    job_id = resp.json()["id"]
    files.write_json(STATE, {"job_id": job_id, "total": total, "step": step})
    print(f"{document_id}: {total} trang, {len(lines)} request, job {job_id}")


def collect(document_id: str) -> None:
    service = get_document_service()
    repo = service.repo
    files = repo.files_for(document_id)
    state = files.read_json(STATE)
    if not state:
        print(f"{document_id}: chưa submit")
        return
    job = httpx.get(f"{API}/batch/jobs/{state['job_id']}", headers=HEADERS, timeout=60).json()
    print(f"{document_id}: {job['status']} {job.get('succeeded_requests')}/{job.get('total_requests')} (lỗi {job.get('failed_requests')})")
    if job["status"] != "SUCCESS" or not job.get("output_file"):
        return
    pdf = get_local_pdf(repo, document_id)
    reader = PdfReader(str(pdf))
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.jsonl"
        with httpx.stream("GET", f"{API}/files/{job['output_file']}/content", headers=HEADERS, timeout=1800, follow_redirects=True) as r:
            r.raise_for_status()
            with out.open("wb") as fh:
                for chunk in r.iter_bytes():
                    fh.write(chunk)
        # giữ bản pages/figures cũ (Docling/pdftotext) để đối chiếu; checkpoint và ảnh cũ thì xoá như khi runner đổi engine
        backup = repo.files.scoped(f"archive/pre_mistral_{date.today():%Y%m%d}/document/{document_id}/")
        for name in ("pages.jsonl", "figures.json"):
            file_bytes = files.get_bytes(name)
            if file_bytes is not None:
                backup.put_bytes(name, file_bytes)
        files.delete_prefix("docling_parts/")
        files.delete_prefix("figures/")
        files.put_text("docling_parts/key.txt", f"engine=mistral;model={settings.MISTRAL_OCR_MODEL}")
        written = 0
        for line in out.open():
            row = json.loads(line)
            a, b = (int(x) for x in row["custom_id"].split("-"))
            resp = row.get("response") or {}
            if resp.get("status_code") != 200:
                # thiếu part thì lúc chạy stage runner tự gọi API thường cho khoảng đó
                logger.warning("%s: trang %s-%s lỗi trong batch: %s", document_id, a, b, row.get("error") or resp)
                continue
            # `index` tính trong file con đã tách nên đổi về số trang sách theo thứ tự trong khoảng a-b
            pages = sorted(resp["body"]["pages"], key=lambda p: p["index"])
            blocks = [blk for i, page in enumerate(pages)
                      for blk in build_page_blocks(page, a + i, float(reader.pages[a + i - 1].mediabox.width))]
            files.write_json(f"docling_parts/part_{a:05d}_{b:05d}.json", save_figures(files, blocks))
            written += 1
    print(f"{document_id}: ghi {written} part — bấm Chạy bước Đọc nội dung (không đặt option pages)")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["submit", "collect"])
    parser.add_argument("document_ids", nargs="+")
    args = parser.parse_args()
    if not settings.MISTRAL_API_KEY:
        raise SystemExit("Thiếu MISTRAL_API_KEY trong knowledge_service/.env")
    for document_id in args.document_ids:
        (submit if args.action == "submit" else collect)(document_id)


if __name__ == "__main__":
    main()
