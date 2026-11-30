import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.models.document_profile import ExtractionConfig

from ..types import FigureDraft, OcrBlock, PageRow
from ..textutil import BODY_LABELS, noise_score, parse_page_ranges
from . import StageError

logger = logging.getLogger(__name__)

# convert(đầu, cuối) -> các khối OCR của khoảng trang; checkpoint/lưu ảnh do service lo
Convert = Callable[[int, int], Awaitable[list[OcrBlock]]]
OnProgress = Callable[[int, int, str], None]
OnLog = Callable[[str], None]
OCR_CONCURRENCY = 4  # số đợt trang gọi OCR cùng lúc; thời gian chủ yếu là chờ API nên chạy song song


def ignore_progress(done: int, total: int, message: str = "") -> None:
    return None


def get_head_key(line: str) -> str:
    return re.sub(r"[^A-Z]", "", line.upper())[:14]


def parse_page_range(spec: object, total: int) -> tuple[int, int]:
    """Option `pages` ("1-300", "40") -> (đầu, cuối) trong [1, total]."""
    if not spec:
        return 1, total
    a, _, b = str(spec).strip().partition("-")
    try:
        lo, hi = int(a), int(b or a)
    except ValueError as e:
        raise StageError(f"Option pages không hợp lệ: {spec!r} (vd '1-300')") from e
    lo, hi = max(1, lo), min(total, hi)
    if lo > hi:
        raise StageError(f"Khoảng trang {spec!r} nằm ngoài sách ({total} trang)")
    return lo, hi


def build_page_row(n: int, header: str, printed: int | None, text: str, noise_set: set[int], offset: int) -> PageRow:
    reason = "profile" if n in noise_set else ("index" if get_head_key(header) == "INDEX" else None)
    return PageRow(page=n, page_printed=printed if printed is not None else n + offset, header=header, text=text,
                   noise=reason is not None, noise_reason=reason, noise_score=noise_score(text))


def build_summary(rows: list[PageRow], first: int, last: int) -> dict:
    """Summary đi thẳng ra API/FE (snake_case)."""
    return {
        "engine": "mistral", "pages": len(rows), "page_range": [first, last],
        "pages_skipped": sum(1 for row in rows if row.noise),
        "pages_empty": sum(1 for row in rows if not row.text.strip()),
        "pages_high_noise": sum(1 for row in rows if row.noise_score > 0.05),
    }


def build_page_rows(by_page: dict[int, list[OcrBlock]], first: int, last: int, total: int, ext: ExtractionConfig) -> list[PageRow]:
    noise_set = parse_page_ranges(ext.noise_pages, total)
    rows = []
    for page in range(first, last + 1):
        header_parts: list[str] = []
        printed_page = None
        lines: list[str] = []
        for block in by_page.get(page, []):
            if block.label == "page_header":
                header_parts.append(block.text)
            if block.label == "page_footer" and block.text.strip().isdigit() and printed_page is None:
                printed_page = int(block.text)
            if block.label in BODY_LABELS:
                # bảng/mục lục là Markdown nhiều dòng: gộp một dòng để chỉ số dòng ổn định
                bullet = "• " if block.label == "list" else ""
                lines.append(bullet + " ".join(block.text.split()))
        rows.append(build_page_row(page, " ".join(header_parts), printed_page, "\n".join(lines), noise_set, ext.page_offset))
    return rows


def get_figures_from_blocks(document_id: str, by_page: dict[int, list[OcrBlock]], first: int, last: int) -> list[FigureDraft]:
    """Hình theo thứ tự trang; `image_key` tương đối, service đổi thành `image_file` khớp `DocumentFigure`."""
    figures: list[FigureDraft] = []
    for page in range(first, last + 1):
        for block in by_page.get(page, []):
            if block.label != "figure" or block.image_key is None:
                continue
            seq = len(figures) + 1
            figures.append(FigureDraft(figure_id=f"{document_id}:f{seq:05d}", document_id=document_id, page=page, seq=seq,
                                       bbox=block.bbox, caption=block.text, image_key=block.image_key))
    return figures


async def extract_pages(pdf: Path, ext: ExtractionConfig, convert: Convert, *, document_id: str = "", pages_opt: object = None,
                        on_progress: OnProgress = ignore_progress,
                        on_log: OnLog = lambda _msg: None) -> tuple[list[PageRow], list[FigureDraft], dict]:
    """PDF -> (các dòng `pages.jsonl`, danh sách hình, summary)."""
    from pypdf import PdfReader

    total = len(PdfReader(str(pdf)).pages)
    first, last = parse_page_range(pages_opt, total)
    step = ext.chunk_pages
    spans = [(span_start, min(span_start + step - 1, last)) for span_start in range(first, last + 1, step)]
    by_page: dict[int, list[OcrBlock]] = {}
    gate = asyncio.Semaphore(OCR_CONCURRENCY)
    finished_spans = 0

    async def read_span(span_start: int, span_end: int) -> None:
        nonlocal finished_spans
        async with gate:
            blocks = await convert(span_start, span_end)
        on_log(f"trang {span_start}-{span_end}: {len(blocks)} khối")
        for block in blocks:
            if first <= block.page <= last:
                by_page.setdefault(block.page, []).append(block)
        finished_spans += 1
        on_progress(finished_spans, len(spans), f"Nhận dạng chữ: xong trang {span_start}-{span_end}")  # ném StageCancelled khi bấm Dừng

    on_progress(0, len(spans), "Nhận dạng chữ")
    # TaskGroup: một đợt lỗi hoặc bị Dừng thì huỷ các đợt còn lại
    try:
        async with asyncio.TaskGroup() as tg:
            for span_start, span_end in spans:
                tg.create_task(read_span(span_start, span_end))
    except ExceptionGroup as eg:
        raise eg.exceptions[0] from None  # service bắt StageCancelled/StageError, không bắt ExceptionGroup
    rows = build_page_rows(by_page, first, last, total, ext)
    figures = get_figures_from_blocks(document_id, by_page, first, last)
    summary = build_summary(rows, first, last)
    summary["figures"] = len(figures)
    return rows, figures, summary
