import asyncio
import base64
import io
import logging
import re
from pathlib import Path
from typing import Any

import httpx
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.config.settings import settings

logger = logging.getLogger(__name__)

# loại block của Mistral -> nhãn của pipeline (`OcrBlock.label`)
_LABELS = {
    "title": "heading", "text": "text", "list": "list", "caption": "caption", "table": "table", "equation": "text",
    "header": "page_header", "footer": "page_footer", "image": "figure",
}
# dùng chung cho gọi thường và batch (`app/scripts/mistral_batch_ocr.py`)
OCR_OPTIONS = {"include_image_base64": True, "extract_header": True, "extract_footer": True, "table_format": "markdown"}
API = "https://api.mistral.ai/v1"


def get_block_text(label: str, content: str) -> list[str]:
    """Bỏ cú pháp Markdown vì pipeline dùng chữ thuần (trừ bảng); mỗi dòng của list là một mục."""
    if label == "table":
        return [content.strip()]
    if label == "list":
        return [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", ln).strip() for ln in content.splitlines() if ln.strip()]
    text = re.sub(r"^#+\s*", "", content.strip())
    if label == "heading":
        text = text.strip("*_ ")
    return [" ".join(text.split())]


def build_page_blocks(page: dict[str, Any], page_no: int, pdf_width: float) -> list[dict[str, Any]]:
    images = {img["id"]: img for img in page.get("images") or []}
    scale = pdf_width / page["dimensions"]["width"]  # bbox của Mistral tính theo pixel ảnh trang; pipeline dùng điểm PDF
    blocks: list[dict[str, Any]] = []
    for blk in page.get("blocks") or []:
        label = _LABELS.get(blk["type"])
        if label is None:
            continue
        if label == "figure":
            m = re.search(r"\]\(([^)]+)\)", blk["content"])
            img = images.get(m.group(1)) if m else None
            if img is None or not img.get("image_base64"):
                logger.warning("Mistral OCR: trang %s có block ảnh không kèm dữ liệu ảnh (%r), bỏ qua", page_no, blk["content"][:60])
                continue
            png = io.BytesIO()
            Image.open(io.BytesIO(base64.b64decode(img["image_base64"].split(",", 1)[-1]))).save(png, format="PNG")
            box = [img["top_left_x"], img["top_left_y"], img["bottom_right_x"], img["bottom_right_y"]]
            blocks.append({"page": page_no, "label": "figure", "text": "", "bbox": [v * scale for v in box], "image_png": png.getvalue()})
            continue
        if label == "caption" and blocks and blocks[-1]["label"] == "figure" and not blocks[-1]["text"]:
            blocks[-1]["text"] = " ".join(blk["content"].split())  # chú thích ngay sau ảnh là của ảnh đó
        blocks.extend({"page": page_no, "label": label, "text": t} for t in get_block_text(label, blk["content"]) if t)
    return blocks


def build_subset_pdf(pdf: Path, first: int, last: int) -> tuple[bytes, list[float]]:
    """PDF con chỉ gồm trang [first, last] + bề rộng từng trang (để đổi bbox ảnh)."""
    reader, writer = PdfReader(str(pdf)), PdfWriter()
    for n in range(first, last + 1):
        writer.add_page(reader.pages[n - 1])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue(), [float(reader.pages[n - 1].mediabox.width) for n in range(first, last + 1)]


class MistralOcrClient:
    async def convert_pages(self, pdf: Path, first: int, last: int) -> list[dict[str, Any]]:
        """Chuyển trang [first, last] qua Mistral OCR -> các block cùng nhãn với `OcrBlock`."""
        # đọc/cắt PDF và giải ảnh là việc CPU: chạy ở thread để các đợt trang khác vẫn gọi API song song
        data, widths = await asyncio.to_thread(build_subset_pdf, pdf, first, last)
        body = {
            "model": settings.MISTRAL_OCR_MODEL, **OCR_OPTIONS,
            "document": {"type": "document_url", "document_url": "data:application/pdf;base64," + base64.b64encode(data).decode()},
        }
        async with httpx.AsyncClient(timeout=600) as client:
            resp = await client.post(f"{API}/ocr", json=body, headers={"Authorization": f"Bearer {settings.MISTRAL_API_KEY}"})
        if resp.status_code != 200:
            logger.error("Mistral OCR lỗi %s ở trang %s-%s: %s", resp.status_code, first, last, resp.text[:500])
            raise RuntimeError(f"Mistral OCR lỗi {resp.status_code}: {resp.text[:300]}")
        pages = resp.json()["pages"]

        def build_blocks() -> list[dict[str, Any]]:
            blocks: list[dict[str, Any]] = []
            for page in pages:
                blocks.extend(build_page_blocks(page, first + page["index"], widths[page["index"]]))
            return blocks

        # dựng block (regex trên markdown) là CPU: chạy ngoài event loop
        return await asyncio.to_thread(build_blocks)
