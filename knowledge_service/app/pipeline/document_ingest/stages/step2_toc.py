import json
import logging
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.infra.llm_client import LLMClient, LLMError

from .. import mapping
from ..textutil import parse_page_ranges
from ..types import PageRow, TocAuto, TocDoc, TocEntry, TocMeta
from . import StageError

logger = logging.getLogger(__name__)

OnProgress = Callable[[int, int, str], None]
OnLog = Callable[[str], None]

DIGEST_HEAD_PAGES = 60
DIGEST_TAIL_PAGES = 15

FIND_PROMPT = """Bạn nhận bản tóm tắt các trang đầu và cuối của một cuốn sách (PDF; OCR có thể nhiễu, bảng ở dạng Markdown). Hãy tìm các trang là MỤC LỤC (danh sách tên phần/chương/mục kèm số trang), thường nằm liền nhau gần đầu sách (đôi khi sau lời nói đầu). Mỗi trang có: page (số trang PDF), chars (số ký tự), head (220 ký tự đầu).

Quy tắc:
- Trang đầu của mục lục thường có chữ CONTENTS / MỤC LỤC / TABLE OF CONTENTS; các trang sau chỉ là các hàng "tên | số trang".
- Không tính lời nói đầu, lời cảm ơn, danh sách hình/bảng, hay mục từ (index) cuối sách.
- Chỉ dùng thông tin được cung cấp; không chắc thì để trống.

Trả về DUY NHẤT JSON hợp lệ: {"toc_pages": [8, 9, 10], "reason": "≤ 15 từ"}"""

PARSE_PROMPT = """Bạn đọc các trang MỤC LỤC của một cuốn sách (OCR có thể nhiễu; bảng ở dạng Markdown "| tên | số trang |") và chuyển thành danh sách mục theo ĐÚNG thứ tự đọc.

Mỗi mục: {"level": 0-3, "title": "...", "printed_page": 123 hoặc null}
- level 0 = PART (phần lớn, vd "PART IV ..."), 1 = SECTION (nhóm/chương, vd "SECTION 2 ECZEMA/DERMATITIS"), 2 = mục/bệnh/chương con có số trang, 3 = mục con thụt vào dưới một mục level 2.
- Tên mục lấy nguyên văn, chỉ sửa lỗi OCR RÕ RÀNG (chữ bị thay ký tự, vd "Lupua Erythematolus" -> "Lupus Erythematosus"); không thêm, bỏ hay gộp mục. Dòng tiêu đề bị ngắt thành nhiều dòng thì gộp một mục.
- printed_page là số trang IN của sách (số Ả Rập). Số La Mã (xxiii) hoặc không có số thì null.
- Bỏ các dòng không phải mục: chữ CONTENTS/MỤC LỤC, tên sách, số trang đứng một mình, dòng kẻ bảng.
- "context" là part/section cuối của nhóm trang trước: dùng để biết mục đầu nhóm này thuộc đâu; KHÔNG lặp lại context thành mục.

Trả về DUY NHẤT JSON hợp lệ: {"entries": [{"level": 1, "title": "...", "printed_page": 61}]}"""


# ---------------------------------------------------------------- đọc chữ các trang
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


def build_digests(texts: dict[int, str], last_page: int) -> list[dict[str, Any]]:
    return [
        {"page": page, "chars": len(text), "head": " ".join(text.split())[:220]}
        for page, text in sorted(texts.items())
        if page <= DIGEST_HEAD_PAGES or page > last_page - DIGEST_TAIL_PAGES
    ]


def get_page_texts(pages: list[int], texts: dict[int, str]) -> dict[int, str]:
    """Chữ các trang mục lục, lấy từ `pages.jsonl`."""
    missing = [page for page in pages if page not in texts]
    if missing:
        raise StageError(f"Bước Đọc nội dung chưa đọc các trang {missing[0]}-{missing[-1]} — hãy chạy lại bước đó với khoảng trang có mục lục.")
    return {page: texts[page] for page in pages}


# ---------------------------------------------------------------- LLM
def find_toc_pages(llm: LLMClient, digests: list[dict[str, Any]]) -> tuple[list[int], str]:
    try:
        data = llm.complete_json(FIND_PROMPT, "Các trang (JSON):\n" + json.dumps(digests, ensure_ascii=False), name="toc_find")
    except LLMError as e:
        logger.warning("LLM không xác định được trang mục lục: %s", e)
        raise StageError(f"AI không xác định được trang mục lục: {e}") from e
    page_values = data.get("toc_pages") if isinstance(data, dict) else None
    pages: list[int] = []
    if isinstance(page_values, list):
        pages = sorted({int(value) for value in page_values if str(value).isdigit()})
    if not pages:
        raise StageError("AI không tìm thấy trang mục lục — hãy nhập số trang mục lục (vd 8-22) rồi thử lại.")
    return pages, str((data or {}).get("reason") or "")[:160]


def clean_toc_entry(item: Any) -> TocEntry | None:
    if not isinstance(item, dict):
        return None
    title = " ".join(str(item.get("title") or "").split()).strip(" |-.")
    if len(title) < 2:
        return None
    try:
        level = max(0, min(int(item.get("level", 2)), 3))
    except (TypeError, ValueError):
        level = 2
    page_value = item.get("printed_page")
    page = None
    if isinstance(page_value, (int, float)) or (isinstance(page_value, str) and page_value.strip().isdigit()):
        page = int(page_value)
    return TocEntry(id="", level=level, kind=mapping.KINDS[level], title=title, printed_page=page)  # id gán sau khi gom đủ mục


def parse_entries(llm: LLMClient, texts: dict[int, str], on_progress: OnProgress,
                  on_log: OnLog) -> tuple[list[TocEntry], list[str]]:
    """LLM đọc các trang mục lục theo nhóm, tuần tự (nhóm sau cần part/section cuối của nhóm trước)."""
    warnings: list[str] = []
    # nhóm tối đa 3 trang / 9000 ký tự mỗi lần gọi LLM
    groups: list[list[int]] = []
    group: list[int] = []
    group_chars = 0
    for page, text in sorted(texts.items()):
        if group and (len(group) >= 3 or group_chars + len(text) > 9000):
            groups.append(group)
            group, group_chars = [], 0
        group.append(page)
        group_chars += len(text)
    if group:
        groups.append(group)
    entries: list[TocEntry] = []
    context: dict[str, str] = {}

    def ask(pages: list[int]) -> list[TocEntry]:
        payload = {"context": context, "pages": [{"page": page, "text": texts[page][:7000]} for page in pages]}
        try:
            data = llm.complete_json(PARSE_PROMPT, "Dữ liệu (JSON):\n" + json.dumps(payload, ensure_ascii=False), name="toc_parse")
        except LLMError as e:
            if len(pages) == 1:
                logger.warning("LLM không đọc được trang mục lục %s: %s", pages[0], e)
                warnings.append(f"AI không đọc được trang mục lục {pages[0]}: {str(e)[:100]}")
                return []
            on_log(f"nhóm trang {pages} lỗi -> đọc từng trang")
            entries = []
            for page in pages:
                entries.extend(ask([page]))
            return entries
        items = data.get("entries") if isinstance(data, dict) else data
        parsed: list[TocEntry] = []
        for item in items or []:
            entry = clean_toc_entry(item)
            if entry is None:
                continue
            entry.toc_page = pages[0] if len(pages) == 1 else None
            parsed.append(entry)
        return parsed

    for group_number, group_pages in enumerate(groups, 1):
        on_progress(group_number - 1, len(groups), f"LLM đọc mục lục: trang {group_pages[0]}-{group_pages[-1]}")
        group_entries = ask(group_pages)
        for entry in group_entries:
            if entry.level == 0:
                context = {"part": entry.title}
            elif entry.level == 1:
                context = {**context, "section": entry.title}
        entries += group_entries
    for number, entry in enumerate(entries, 1):
        entry.id = f"t{number:04d}"
    return entries, warnings


def flag_suspects(entries: list[TocEntry]) -> int:
    """Số trang in phải tăng dần. Giữ dãy không giảm dài nhất; mục ngoài dãy đó (hay là chữ số bị OCR sai) bị đánh dấu."""
    numbered = [entry for entry in entries if entry.printed_page is not None]
    pages = [entry.printed_page for entry in numbered if entry.printed_page is not None]
    count = len(pages)
    # quy hoạch động: độ dài dãy không giảm dài nhất kết thúc tại i, và phần tử đứng trước nó trong dãy
    best_length = [1] * count
    previous = [-1] * count
    for i in range(count):
        for j in range(i):
            if pages[j] <= pages[i] and best_length[j] + 1 > best_length[i]:
                best_length[i] = best_length[j] + 1
                previous[i] = j
    kept: set[int] = set()
    position = max(range(count), key=lambda i: best_length[i], default=-1)
    while position >= 0:
        kept.add(position)
        position = previous[position]

    flagged = 0
    for position, entry in enumerate(numbered):
        is_suspect = position not in kept
        entry.suspect = is_suspect
        if is_suspect:
            entry.suspect_reason = "số trang không tăng dần (có thể đọc sai chữ số)"
            flagged += 1
    return flagged


# ---------------------------------------------------------------- chạy / tổng kết
def locate_toc_pages(llm: LLMClient, texts: dict[int, str], pages_opt: object) -> tuple[list[int], str, str]:
    last_page = max(texts)
    explicit = str(pages_opt or "").strip()
    if explicit:
        pages = sorted(parse_page_ranges(explicit.split(","), last_page))
        if not pages:
            raise StageError(f"Số trang mục lục không hợp lệ: {explicit!r} (ví dụ đúng: 8-22)")
        return pages, "user", "do bạn nhập"
    pages, reason = find_toc_pages(llm, build_digests(texts, last_page))
    return pages, "llm", reason


def read_toc(rows: list[PageRow], llm: LLMClient, pages_opt: object = None, on_progress: OnProgress = lambda *_: None,
             on_log: OnLog = lambda _msg: None) -> TocAuto:
    """Trang mục lục + chữ trang -> kết quả máy `toc.auto.json` (chưa áp override/độ lệch)."""
    if not rows:
        raise StageError("Chưa có chữ của sách — hãy làm bước Đọc nội dung trước.")
    page_texts = {row.page: row.text for row in rows}
    on_progress(0, 3, "xác định trang mục lục")
    pages, source, reason = locate_toc_pages(llm, page_texts, pages_opt)
    on_log(f"trang mục lục ({source}): {pages[0]}-{pages[-1]} ({len(pages)} trang) — {reason}")
    on_progress(1, 3, "đọc chữ các trang mục lục")
    texts = get_page_texts(pages, page_texts)
    if not any(text.strip() for text in texts.values()):
        raise StageError("Các trang mục lục không có chữ — hãy kiểm tra lại số trang mục lục.")
    entries, warnings = parse_entries(llm, texts, on_progress, on_log)
    if not entries:
        raise StageError("AI không đọc ra mục nào từ các trang mục lục.")
    flagged = flag_suspects(entries)
    if flagged:
        warnings.append(f"{flagged} mục có số trang không tăng dần theo thứ tự mục lục (thường do đọc sai chữ số) — vui lòng kiểm tra các mục được tô vàng.")
    return TocAuto(toc_pages=pages, pages_source=source, entries=entries, meta=TocMeta(warnings=warnings, reason=reason))


def summarize_toc(doc: TocDoc) -> dict[str, Any]:
    """Summary hiển thị cho người duyệt, tính từ `toc.json`."""
    by_level = Counter(entry.level for entry in doc.entries)
    summary: dict[str, Any] = {
        "toc_pages": f"{doc.toc_pages[0]}-{doc.toc_pages[-1]}", "pages_source": doc.pages_source, "entries": len(doc.entries),
        "parts": by_level.get(0, 0), "sections": by_level.get(1, 0), "topics": by_level.get(2, 0) + by_level.get(3, 0),
        "suspect": sum(1 for entry in doc.entries if entry.suspect), "offset": doc.offset, "anchored": doc.anchored,
    }
    if doc.warnings:
        summary["warnings"] = doc.warnings
    return summary
