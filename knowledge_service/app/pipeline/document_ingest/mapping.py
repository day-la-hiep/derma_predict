import logging
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from typing import Any, TypeVar

from .textutil import norm, upper_ratio
from .types import PageRow, TocAuto, TocDoc, TocEntry, TocNode

PREFIX_SCORE = 0.95  # độ giống quy ước cho dòng mở đầu bằng đúng tiêu đề (xem `is_prefix_hit`)
MAX_PREFIX_LINE = 600  # dòng dài hơn thế không còn là "tiêu đề dính liền đoạn văn"
ANCHOR_CUTOFF = 0.82  # độ giống tối thiểu để coi một dòng là tiêu đề của mục
OFFSET_CUTOFF = 0.88  # chặt hơn: dùng để bỏ phiếu độ lệch, một lần khớp sai làm lệch cả sách
MIN_VOTES = 3
# Trang kế bên được ưu tiên ít hơn trang dự kiến một chút.
NEIGHBOR_PENALTY = 0.02

logger = logging.getLogger(__name__)

T = TypeVar("T", TocEntry, TocNode)
Line = tuple[int, int, str]  # (trang, chỉ số dòng, chữ chuẩn hoá)
# kết quả tìm dòng: (độ giống, trang, chỉ số dòng)
LineMatch = tuple[float, int | None, int | None]


def get_heading_lines(rows: list[PageRow], skip: set[int]) -> list[Line]:
    """Các dòng ngắn của thân sách (bỏ trang mục lục và trang nhiễu): ứng viên để khớp tên mục."""
    lines: list[Line] = []
    for row in rows:
        if row.noise or row.page in skip:
            continue
        for line_index, line in enumerate(row.text.split("\n")):
            text = line.strip().lstrip("• ")
            if not 4 <= len(text) <= 110:
                continue
            normalized = norm(text)
            if len(normalized) >= 4:
                lines.append((row.page, line_index, normalized))
    return lines


def get_prefix_lines(rows: list[PageRow], skip: set[int]) -> dict[int, list[tuple[int, str]]]:
    """Mọi dòng của thân sách theo trang"""
    lines_by_page: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for row in rows:
        if row.noise or row.page in skip:
            continue
        for line_index, line in enumerate(row.text.split("\n")):
            text = line.strip().lstrip("• ")
            if 4 <= len(text) <= MAX_PREFIX_LINE:
                lines_by_page[row.page].append((line_index, text[:200]))
    return lines_by_page


def is_prefix_hit(title: str, title_norm: str, raw_line: str) -> bool:
    """Dòng mở đầu bằng đúng tiêu đề VIẾT HOA"""
    if len(title_norm) < 6:
        return False
    head = norm(raw_line[: len(title) + 6])
    if not head.startswith(title_norm):
        return False
    ends_at_word = len(head) == len(title_norm) or head[len(title_norm)] == " "
    return ends_at_word and upper_ratio(raw_line[: len(title)]) >= 0.8


def build_token_index(lines: list[Line]) -> dict[str, list[int]]:
    line_indexes_by_token: dict[str, list[int]] = defaultdict(list)
    for position, (_, _, normalized) in enumerate(lines):
        for token in set(normalized.split()):
            if len(token) >= 5:
                line_indexes_by_token[token].append(position)
    return line_indexes_by_token


def is_close_len(a: str, b: str) -> bool:
    return abs(len(a) - len(b)) <= max(6, len(a) * 0.4)


def find_matches(title_norm: str, lines: list[Line], token_index: dict[str, list[int]], cutoff: float) -> list[tuple[int, int, float]]:
    """(trang, dòng, độ giống) các dòng giống tên mục; chỉ so với dòng chứa một từ dài của tên (khỏi so mọi dòng)."""
    long_tokens = sorted({token for token in title_norm.split() if len(token) >= 5}, key=len, reverse=True)[:2]
    candidate_positions: set[int] = set()
    for token in long_tokens:
        candidate_positions.update(token_index.get(token, []))

    matches: list[tuple[int, int, float]] = []
    for position in candidate_positions:
        page, line_index, normalized = lines[position]
        if not is_close_len(title_norm, normalized):
            continue
        similarity = SequenceMatcher(None, title_norm, normalized).ratio()
        if similarity >= cutoff:
            matches.append((page, line_index, similarity))
    return matches


def estimate_offset(rows: list[PageRow], entries: list[TocEntry], skip: set[int]) -> tuple[int | None, dict[str, Any]]:
    """Bỏ phiếu độ lệch. Trả (độ lệch | None, thông tin để hiển thị cho người duyệt)."""
    lines = get_heading_lines(rows, skip)
    if not lines:
        return None, {"matched": 0}
    token_index = build_token_index(lines)

    votes: Counter[int] = Counter()
    matched = 0
    for entry in entries:
        if entry.printed_page is None or entry.suspect:
            continue
        title_norm = norm(entry.title)
        if len(title_norm) < 8:
            continue
        matches = find_matches(title_norm, lines, token_index, OFFSET_CUTOFF)
        matched_pages = {page for page, _, _ in matches}
        # tên lặp ở nhiều trang (vd nhãn) không đủ tin
        if not matches or len(matched_pages) > 3:
            continue
        matched += 1
        for page, _, _ in matches:
            votes[page - entry.printed_page] += 1

    if not votes:
        return None, {"matched": matched}
    best_offset, support = votes.most_common(1)[0]
    total_votes = sum(votes.values())
    info = {"matched": matched, "votes": dict(votes.most_common(5)), "support": support}
    if support < MIN_VOTES or support < 0.4 * total_votes:
        return None, info
    return int(best_offset), info


def find_best_line(title: str, heading_lines: dict[int, list[tuple[int, str]]], prefix_lines: dict[int, list[tuple[int, str]]],
                   pages: list[int]) -> LineMatch:
    """Dòng giống tên mục nhất trong các `pages` (trang đầu danh sách được ưu tiên nhẹ)."""
    title_norm = norm(title)
    best: LineMatch = (0.0, None, None)
    for rank, page in enumerate(pages):
        penalty = NEIGHBOR_PENALTY if rank else 0
        for line_index, normalized in heading_lines.get(page, []):
            if not is_close_len(title_norm, normalized):
                continue
            score = SequenceMatcher(None, title_norm, normalized).ratio() - penalty
            if score > best[0]:
                best = (score, page, line_index)
        prefix_score = PREFIX_SCORE - penalty
        for line_index, raw_line in prefix_lines.get(page, []):
            if prefix_score > best[0] and is_prefix_hit(title, title_norm, raw_line):
                best = (prefix_score, page, line_index)
    return best


def anchor_entries(entries: list[TocEntry], rows: list[PageRow], offset: int, skip: set[int], total: int) -> int:
    """Gán `pdf_page`, `anchor_line`, `anchored`, `out_of_range` cho từng mục (sửa tại chỗ). Trả số mục đã neo."""
    heading_lines: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for page, line_index, normalized in get_heading_lines(rows, skip):
        heading_lines[page].append((line_index, normalized))
    prefix_lines = get_prefix_lines(rows, skip)

    anchored = 0
    previous_page = 1
    for entry in entries:
        entry.pdf_page = entry.anchor_line = None
        entry.anchored = entry.out_of_range = False
        if entry.printed_page is None:
            continue
        expected_page = entry.printed_page + offset
        if total and expected_page > total:  # PDF chỉ là một phần của sách: mục này nằm ngoài các trang đang có
            entry.out_of_range = True
            entry.pdf_page = expected_page
            continue
        score, page, line_index = find_best_line(entry.title, heading_lines, prefix_lines,
                                                 [expected_page, expected_page - 1, expected_page + 1])
        if score >= ANCHOR_CUTOFF and page is not None:
            entry.pdf_page, entry.anchor_line, entry.anchored = page, line_index, True
            anchored += 1
        else:
            entry.pdf_page = expected_page
        if entry.pdf_page < previous_page:  # trang lùi (OCR sai số trang): giữ thứ tự đọc và báo
            entry.pdf_page = previous_page
            entry.suspect = True
            entry.suspect_reason = entry.suspect_reason or "số trang lùi so với mục trước"
        previous_page = max(previous_page, entry.pdf_page)

    # part/section không có số trang: bắt đầu cùng trang với mục con đầu tiên; thử neo bằng chính tiêu đề của nó
    next_page: int | None = None
    for entry in reversed(entries):
        if entry.pdf_page is not None:
            next_page = entry.pdf_page
            continue
        if entry.printed_page is not None or next_page is None:
            continue
        entry.pdf_page = next_page
        score, page, line_index = find_best_line(entry.title, heading_lines, prefix_lines, [next_page, next_page - 1])
        if score >= ANCHOR_CUTOFF and page is not None:
            entry.pdf_page, entry.anchor_line, entry.anchored = page, line_index, True
            anchored += 1
    return anchored


KINDS = {0: "part", 1: "section", 2: "topic", 3: "sub"}


def find_title_line(title_key: str, lines_by_page: dict[int, list[str]], pages: list[int], after: tuple[int, int]) -> tuple[int, int] | None:
    """Dòng đầu tiên sau `after` bắt đầu bằng tiêu đề (đã chuẩn hoá), xét lần lượt các trang `pages`."""
    for page in pages:
        for line_index, line in enumerate(lines_by_page.get(page, [])):
            # khớp đầu dòng: tiêu đề hay dính liền nội dung, vd "a) Chẩn đoán xác định: chủ yếu dựa vào lâm sàng"
            if (page, line_index) > after and (line == title_key or line.startswith(title_key + " ")):
                return page, line_index
    return None


def anchor_outline_entries(entries: list[TocEntry], rows: list[PageRow]) -> int:
    """Neo mục outline vào dòng tiêu đề, theo thứ tự đọc (sửa tại chỗ). Trả số mục đã neo."""
    lines_by_page = {row.page: [norm(line) for line in row.text.split("\n")] for row in rows if not row.noise}
    cursor = (0, -1)
    anchored = 0
    for entry in entries:
        page = entry.pdf_page or cursor[0]
        entry.anchor_line, entry.anchored = None, False
        title_key = norm(entry.title)
        # tiêu đề nằm cuối trang ghi trong outline có thể bị OCR đẩy sang đầu trang sau
        hit = find_title_line(title_key, lines_by_page, [page, page + 1], cursor) if title_key else None
        if hit is None:
            logger.warning("Không neo được mục outline %r ở trang %s", entry.title, page)
            entry.pdf_page = max(page, cursor[0])  # giữ thứ tự đọc; chunk của mục bắt đầu từ đầu trang
            continue
        entry.pdf_page, entry.anchor_line, entry.anchored = hit[0], hit[1], True
        cursor = hit
        anchored += 1
    return anchored


def estimate_printed_offset(rows: list[PageRow]) -> int | None:
    """Độ lệch trang PDF - trang in phổ biến nhất trong `pages.jsonl` (số trang in đọc từ chân trang)."""
    offsets = Counter(row.page - row.page_printed for row in rows if not row.noise)
    return offsets.most_common(1)[0][0] if offsets else None


def build_outline_toc(auto: TocAuto, rows: list[PageRow], total_pages: int) -> TocDoc:
    entries = [entry.model_copy(deep=True) for entry in auto.entries]
    build_tree(entries)
    anchored = anchor_outline_entries(entries, rows)
    offset = estimate_printed_offset(rows)
    for entry in entries:
        entry.printed_page = entry.pdf_page - offset if entry.pdf_page is not None and offset is not None else None
    warnings = []
    if anchored < len(entries):
        warnings.append(f"{len(entries) - anchored}/{len(entries)} mục chưa neo được dòng tiêu đề: sửa tiêu đề hoặc trang trong outline rồi upload lại.")
    return TocDoc(toc_pages=[], pages_source=auto.pages_source, entries=entries, offset=offset, offset_info={"source": "pages"},
                  total_pages=total_pages, anchored=anchored, warnings=warnings)


def build_tree(nodes: list[T]) -> None:
    """Cha = mục có cấp thấp hơn gần nhất phía trên. Gán `parent_id`, `path`; sửa tại chỗ."""
    ancestors: list[T] = []
    for node in nodes:
        while ancestors and ancestors[-1].level >= node.level:
            ancestors.pop()
        node.parent_id = ancestors[-1].id if ancestors else None
        node.path = [ancestor.title for ancestor in ancestors] + [node.title]
        ancestors.append(node)


def apply_overrides(entries: list[TocEntry], overrides: dict[str, Any]) -> list[TocEntry]:
    """Áp override của người duyệt (sửa / xoá / thêm mục) lên danh sách mục máy đọc."""
    deleted_ids = set(overrides.get("_deleted") or [])
    result: list[TocEntry] = []
    for entry in entries:
        if entry.id in deleted_ids:
            continue
        edited = entry.model_copy(deep=True)
        edit = overrides.get(entry.id) or {}
        for field in ("title", "level", "printed_page"):
            if field in edit:
                setattr(edited, field, edit[field])
        if "level" in edit:
            edited.kind = KINDS.get(int(edit["level"]), "topic")
        edited.edited = bool(edit)
        if edited.edited and "printed_page" in edit:
            edited.suspect = False
        result.append(edited)

    for added in overrides.get("_added") or []:
        level = max(0, min(int(added.get("level", 2)), 3))
        new_entry = TocEntry(id=added["id"], level=level, kind=KINDS[level], title=added.get("title", ""),
                             printed_page=added.get("printed_page"), toc_page=None, edited=True, added=True, suspect=False)
        # chèn ngay sau mục `after`; không thấy thì cuối danh sách
        position = len(result)
        for index, existing in enumerate(result):
            if existing.id == added.get("after"):
                position = index + 1
                break
        result.insert(position, new_entry)
    return result


def build_toc(auto: TocAuto, overrides: dict[str, Any], rows: list[PageRow], total_pages: int) -> TocDoc:
    """Áp override lên kết quả AI (`toc.auto.json`), dựng cây + độ lệch + neo -> nội dung `toc.json` (hàm thuần, không ghi file)."""
    if auto.pages_source == "outline":
        return build_outline_toc(auto, rows, total_pages)  # cây do người soạn: không áp override sửa mục của mục lục cũ
    entries = apply_overrides(auto.entries, overrides)
    skip = set(auto.toc_pages)
    if overrides.get("_offset") is not None:
        offset, offset_info = int(overrides["_offset"]), {"source": "user"}
    else:
        offset, offset_info = estimate_offset(rows, entries, skip)
        offset_info["source"] = "auto"
    build_tree(entries)

    anchored = 0
    warnings = list(auto.meta.warnings)
    if offset is not None:
        anchored = anchor_entries(entries, rows, offset, skip, total_pages)
    else:
        warnings.append("Chưa xác định được độ chênh lệch giữa số trang in và số trang trong file PDF: hãy nhập tay, "
                        "hoặc làm bước Đọc nội dung để hệ thống tự tính.")
    return TocDoc(toc_pages=auto.toc_pages, pages_source=auto.pages_source, entries=entries, offset=offset, offset_info=offset_info,
                  total_pages=total_pages, anchored=anchored, warnings=warnings)
