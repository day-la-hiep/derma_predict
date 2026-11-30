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
        "pages_skipped": sum(1 for r in rows if r.noise),
        "pages_empty": sum(1 for r in rows if not r.text.strip()),
        "pages_high_noise": sum(1 for r in rows if r.noise_score > 0.05),
    }


def build_page_rows(by_page: dict[int, list[OcrBlock]], first: int, last: int, total: int, ext: ExtractionConfig) -> list[PageRow]:
    noise_set = parse_page_ranges(ext.noise_pages, total)
    rows = []
    for n in range(first, last + 1):
        blocks = by_page.get(n, [])
        header = " ".join(b.text for b in blocks if b.label == "page_header")
        printed = next((int(b.text) for b in blocks if b.label == "page_footer" and b.text.strip().isdigit()), None)
        # bảng/mục lục là Markdown nhiều dòng: gộp một dòng để chỉ số dòng ổn định
        lines = [("• " if b.label == "list" else "") + " ".join(b.text.split()) for b in blocks if b.label in BODY_LABELS]
        rows.append(build_page_row(n, header, printed, "\n".join(lines), noise_set, ext.page_offset))
    return rows


def get_figures_from_blocks(document_id: str, by_page: dict[int, list[OcrBlock]], first: int, last: int) -> list[FigureDraft]:
    """Hình theo thứ tự trang; `image_key` tương đối, service đổi thành `image_file` khớp `DocumentFigure`."""
    out: list[FigureDraft] = []
    for n in range(first, last + 1):
        for blk in by_page.get(n, []):
            if blk.label != "figure" or blk.image_key is None:
                continue
            seq = len(out) + 1
            out.append(FigureDraft(figure_id=f"{document_id}:f{seq:05d}", document_id=document_id, page=n, seq=seq,
                                   bbox=blk.bbox, caption=blk.text, image_key=blk.image_key))
    return out


async def extract_pages(pdf: Path, ext: ExtractionConfig, convert: Convert, *, document_id: str = "", pages_opt: object = None,
                        on_progress: OnProgress = ignore_progress,
                        on_log: OnLog = lambda _msg: None) -> tuple[list[PageRow], list[FigureDraft], dict]:
    """PDF -> (các dòng `pages.jsonl`, danh sách hình, summary)."""
    from pypdf import PdfReader

    total = len(PdfReader(str(pdf)).pages)
    first, last = parse_page_range(pages_opt, total)
    step = ext.chunk_pages
    spans = [(a, min(a + step - 1, last)) for a in range(first, last + 1, step)]
    by_page: dict[int, list[OcrBlock]] = {}
    gate, done = asyncio.Semaphore(OCR_CONCURRENCY), [0]

    async def read_span(a: int, b: int) -> None:
        async with gate:
            blocks = await convert(a, b)
        on_log(f"trang {a}-{b}: {len(blocks)} khối")
        for blk in blocks:
            if first <= blk.page <= last:
                by_page.setdefault(blk.page, []).append(blk)
        done[0] += 1
        on_progress(done[0], len(spans), f"Nhận dạng chữ: xong trang {a}-{b}")  # ném StageCancelled khi bấm Dừng

    on_progress(0, len(spans), "Nhận dạng chữ")
    # TaskGroup: một đợt lỗi hoặc bị Dừng thì huỷ các đợt còn lại
    try:
        async with asyncio.TaskGroup() as tg:
            for a, b in spans:
                tg.create_task(read_span(a, b))
    except ExceptionGroup as eg:
        raise eg.exceptions[0] from None  # service bắt StageCancelled/StageError, không bắt ExceptionGroup
    rows = build_page_rows(by_page, first, last, total, ext)
    figures = get_figures_from_blocks(document_id, by_page, first, last)
    summary = build_summary(rows, first, last)
    summary["figures"] = len(figures)
    return rows, figures, summary
