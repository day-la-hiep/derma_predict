import logging
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import mapping
from ..types import PageRow, TocAuto, TocDoc, TocEntry
from . import StageError

logger = logging.getLogger(__name__)

# "## BỆNH CHỐC  p9" hoặc "### 4. ĐIỀU TRỊ  p11  [skip]": số `#` = cấp, pN = trang PDF chứa tiêu đề; nhãn [..] cuối dòng bỏ qua
OUTLINE_LINE = re.compile(r"^(#+)\s+(.+?)\s+p(\d+)(?:\s+\[[^\]]*\])*\s*$")
MAX_LEVEL = 9


def count_pages(rows: list[PageRow], pdf: Callable[[], Path]) -> int:
    if rows:
        return max(r.page for r in rows)
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(pdf())).pages)
    except StageError:
        raise
    except Exception as e:
        logger.warning("pypdf không đọc được PDF: %s", e)
        raise StageError(f"Không đọc được PDF: {e}") from e


def parse_outline(text: str) -> list[TocEntry]:
    """Outline Markdown -> các mục theo thứ tự đọc; dòng không bắt đầu bằng `#` (chú thích, dòng trống) bỏ qua."""
    entries: list[TocEntry] = []
    bad_lines: list[int] = []
    # chú thích HTML bị xoá nhưng giữ số dòng để báo lỗi đúng dòng
    for number, raw in enumerate(re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), text, flags=re.S).splitlines(), 1):
        line = raw.strip()
        if not line.startswith("#"):
            continue
        match = OUTLINE_LINE.match(line)
        if match is None or len(match[1]) > MAX_LEVEL:
            bad_lines.append(number)
            continue
        level = len(match[1])
        entries.append(TocEntry(id=f"t{len(entries) + 1:04d}", level=level, kind=mapping.KINDS.get(level, "sub"),
                                title=" ".join(match[2].split()), pdf_page=int(match[3])))
    if bad_lines:
        shown = ", ".join(str(n) for n in bad_lines[:10])
        raise StageError(f"Outline sai định dạng ở dòng {shown}: mỗi mục cần dạng '## Tiêu đề  p12' (tối đa {MAX_LEVEL} dấu #).")
    if not entries:
        raise StageError("Outline không có mục nào (dòng mục bắt đầu bằng '#').")
    return entries


def read_outline(rows: list[PageRow], text: str) -> TocAuto:
    """Outline đã upload + chữ các trang -> `toc.auto.json` (chưa neo vào dòng)."""
    if not rows:
        raise StageError("Chưa có chữ của sách — hãy làm bước Đọc nội dung trước.")
    entries = parse_outline(text)
    last_page = max(row.page for row in rows)
    outside = [entry for entry in entries if entry.pdf_page is not None and not 1 <= entry.pdf_page <= last_page]
    if outside:
        raise StageError(f"{len(outside)} mục có trang ngoài 1–{last_page}, ví dụ '{outside[0].title}' p{outside[0].pdf_page}.")
    return TocAuto(toc_pages=[], pages_source="outline", entries=entries)


def summarize_toc(doc: TocDoc) -> dict[str, Any]:
    """Summary hiển thị cho người duyệt, tính từ `toc.json`."""
    by_level = Counter(entry.level for entry in doc.entries)
    summary: dict[str, Any] = {
        "pages_source": doc.pages_source, "entries": len(doc.entries), "levels": dict(sorted(by_level.items())),
        "suspect": sum(1 for entry in doc.entries if entry.suspect), "offset": doc.offset, "anchored": doc.anchored,
    }
    if doc.toc_pages:
        summary["toc_pages"] = f"{doc.toc_pages[0]}-{doc.toc_pages[-1]}"
    unanchored = [f"{entry.title} (p{entry.pdf_page})" for entry in doc.entries if not entry.anchored and not entry.out_of_range]
    if unanchored:
        summary["unanchored"] = unanchored
    if doc.warnings:
        summary["warnings"] = doc.warnings
    return summary
