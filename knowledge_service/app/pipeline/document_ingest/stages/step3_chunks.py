import re
from bisect import bisect_right
from collections.abc import Callable
from typing import Any

from .. import mapping
from app.dto.base.document import DocumentChunk
from app.models.document_profile import ChunkingConfig
from ..types import ChunkUnit, PageRow, TocDoc, TocNode
from . import StageError

OnProgress = Callable[[int, int, str], None]

_SENT = re.compile(r"(?<=[.!?])\s+")


def est_tokens(text: str) -> int:
    """Ước lượng token (không dùng tokenizer thật): lớn hơn của ~1.3 token/từ và ~1 token/4 ký tự."""
    return int(max(len(text.split()) * 1.3, len(text) / 4)) + 1


def split_unit(text: str, max_tokens: int) -> list[str]:
    """Một khối chữ dài quá mức: cắt theo câu, câu quá dài cắt theo từ."""
    pieces: list[str] = []
    current = ""
    for sentence in _SENT.split(text):
        words = sentence.split()
        while est_tokens(" ".join(words)) > max_tokens:  # câu dài bất thường: cắt theo từ, theo đúng phép ước lượng token
            word_count = max(1, int(max_tokens / 1.3))
            while word_count > 1 and est_tokens(" ".join(words[:word_count])) > max_tokens:
                word_count -= 1
            if current:
                pieces.append(current)
                current = ""
            pieces.append(" ".join(words[:word_count]))
            words = words[word_count:]
        sentence = " ".join(words)
        if current and est_tokens(current + " " + sentence) > max_tokens:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def build_toc_nodes(doc: TocDoc, max_page: int) -> list[TocNode]:
    """Cây mục lục -> các nút có điểm bắt đầu"""
    nodes: list[TocNode] = []
    previous_start = (0, -1)
    for entry in doc.entries:
        page = entry.pdf_page
        if page is None or entry.out_of_range or not 1 <= page <= max_page:
            continue
        line = entry.anchor_line if entry.anchored and entry.anchor_line is not None else -1
        # mục không được bắt đầu trước mục phía trên nó (giữ thứ tự đọc)
        start = max((page, line), previous_start)
        anchored = entry.anchored and start == (page, line)
        previous_start = start
        nodes.append(TocNode(id=entry.id, title=entry.title, level=entry.level, kind=entry.kind, page=start[0],
                             line=start[1] if anchored else -1, anchored=anchored, printed_page=entry.printed_page,
                             suspect=entry.suspect))
    mapping.build_tree(nodes)  # cha/đường dẫn tính lại trên các mục còn lại

    # khoảng trang theo mục lục: tới trang của mục kế cùng cấp trở lên
    for index, node in enumerate(nodes):
        end_page = max_page
        for later in nodes[index + 1:]:
            if later.level <= node.level:
                end_page = later.page
                break
        node.page_hint = [node.page, max(node.page, end_page)]
    return nodes


def get_common_prefix(paths: list[list[str]]) -> list[str]:
    prefix: list[str] = []
    for headings_at_depth in zip(*paths):
        if len(set(headings_at_depth)) != 1:
            break
        prefix.append(headings_at_depth[0])
    return prefix


def split_into_regions(nodes: list[TocNode], units: list[tuple[int, int, str]], boundary_level: int) -> tuple[list[list[ChunkUnit]], int]:
    """Chia chữ cho mục chứa nó rồi gom thành các vùng"""
    node_by_id = {node.id: node for node in nodes}
    starts = [(node.page, node.line) for node in nodes]
    heading_lines = {(node.page, node.line) for node in nodes if node.anchored}  # dòng tiêu đề đã neo: chính tiêu đề, không phải thân

    def get_region_id(node: TocNode) -> str:
        # vùng = mục tổ tiên ở cấp `boundary_level`; chunk không vắt qua ranh giới vùng
        while node.level > boundary_level and node.parent_id:
            node = node_by_id[node.parent_id]
        return node.id

    regions: list[list[ChunkUnit]] = []
    last_region_id = None
    last_node_index = None
    outside = 0
    for page, line, text in units:
        if (page, line) in heading_lines or not text.strip():
            continue
        node_index = bisect_right(starts, (page, line)) - 1
        if node_index < 0:
            outside += 1
            continue
        node = nodes[node_index]
        region_id = get_region_id(node)
        if region_id != last_region_id:
            regions.append([])
            last_region_id = region_id
        if node_index != last_node_index:  # vào một mục mới: tiêu đề của nó mở đầu phần chữ của mục
            heading = "#" * (node.level + 1) + " " + node.title
            regions[-1].append(ChunkUnit(node=node, page=page, text=heading, heading=True))
            last_node_index = node_index
        regions[-1].append(ChunkUnit(node=node, page=page, text=text, heading=False))
    return regions, outside


def pack_units(region: list[ChunkUnit], cfg: ChunkingConfig) -> list[list[ChunkUnit]]:
    """Cắt một vùng thành các nhóm item vừa `max_tokens` (item quá dài được cắt theo câu)."""
    sized_units: list[ChunkUnit] = []
    for unit in region:
        if est_tokens(unit.text) <= cfg.max_tokens:
            sized_units.append(unit)
            continue
        for piece in split_unit(unit.text, cfg.max_tokens):
            sized_units.append(unit.model_copy(update={"text": piece, "heading": False}))

    groups: list[list[ChunkUnit]] = []
    current: list[ChunkUnit] = []
    for unit in sized_units:
        combined_text = "\n".join(item.text for item in current + [unit])
        if current and est_tokens(combined_text) > cfg.max_tokens:
            groups.append(current)
            current = []
        current.append(unit)
    if current:
        groups.append(current)

    # tiêu đề đứng một mình ở cuối nhóm thì chuyển xuống nhóm sau (tránh chunk chỉ có tiêu đề)
    for index in range(len(groups) - 1):
        while len(groups[index]) > 1 and groups[index][-1].heading:
            groups[index + 1].insert(0, groups[index].pop())
    return [group for group in groups if group]


def build_chunks(nodes: list[TocNode], units: list[tuple[int, int, str]], cfg: ChunkingConfig, *, document_id: str, document_title: str,
                 printed_offset: int, figure_pages: list[tuple[str, int]] | None = None) -> tuple[list[DocumentChunk], int]:
    """`figure_pages` = [(figure_id, trang)] của các hình trong sách."""
    node_by_id = {node.id: node for node in nodes}
    regions, outside = split_into_regions(nodes, units, cfg.boundary_level)
    chunks: list[DocumentChunk] = []
    for region in regions:
        for group in pack_units(region, cfg):
            member_ids = list(dict.fromkeys(unit.node.id for unit in group))
            first = node_by_id[member_ids[0]]
            paths = [node_by_id[member_id].path for member_id in member_ids]
            path = get_common_prefix(paths) if len(paths) > 1 else paths[0]
            text = "\n".join(unit.text for unit in group)
            pages = [unit.page for unit in group]
            first_page, last_page = min(pages), max(pages)
            crumb_parts = [document_title, *path] if cfg.breadcrumb and document_title else path
            crumb = " > ".join(crumb_parts)
            figure_ids = [figure_id for figure_id, page in figure_pages or [] if first_page <= page <= last_page]
            seq = len(chunks) + 1
            chunks.append(DocumentChunk(
                chunk_id=f"{document_id}:c{seq:05d}", seq=seq, document_id=document_id, text=text,
                context_text=f"{crumb}\n{text}" if crumb else text,
                # ảnh theo khoảng trang: chunk trải nhiều trang thì nhận ảnh của mọi trang đó (có thể trùng giữa các chunk)
                figure_ids=figure_ids,
                toc_path=path, toc_node_ids=member_ids, level=first.level,
                pages_hint=first.page_hint,
                # ranh giới chỉ chính xác tới trang khi mục chưa neo được dòng và chunk bắt đầu ở trang của mục đó
                boundary=not first.anchored and first_page == first.page,
                suspect=any(node_by_id[member_id].suspect for member_id in member_ids),
                page_start=first_page, page_end=last_page,
                page_printed_start=first_page - printed_offset, page_printed_end=last_page - printed_offset,
                tokens=est_tokens(text), chars=len(text),
            ))
    return chunks, outside


def build_review(chunks: list[DocumentChunk], cfg: ChunkingConfig) -> list[dict]:
    review: list[dict] = []
    for chunk in chunks:
        reasons: list[str] = []
        if chunk.tokens > cfg.max_tokens * 1.1:
            reasons.append(f"quá dài (~{round(chunk.tokens / 1.3)} từ)")
        elif chunk.tokens < cfg.min_tokens:
            reasons.append(f"quá ngắn (~{round(chunk.tokens / 1.3)} từ)")
        if chunk.boundary:
            reasons.append("vị trí bắt đầu mục chỉ chính xác đến trang")
        if chunk.suspect:
            reasons.append("mục cần kiểm tra")
        if reasons:
            review.append({"id": chunk.chunk_id, "reason": "; ".join(reasons), "page": chunk.page_start})
    return review


def summarize_chunks(chunks: list[DocumentChunk], nodes: list[TocNode], doc: TocDoc, outside: int, cfg: ChunkingConfig) -> dict[str, Any]:
    token_counts = sorted(chunk.tokens for chunk in chunks)
    summary: dict[str, Any] = {
        "chunks": len(chunks),
        "tokens": {"min": token_counts[0], "median": token_counts[len(token_counts) // 2], "max": token_counts[-1]},
        "toc_entries_used": len(nodes), "toc_entries_total": len(doc.entries), "offset": doc.offset,
        "boundary_chunks": sum(1 for chunk in chunks if chunk.boundary),
        "suspect_chunks": sum(1 for chunk in chunks if chunk.suspect),
        "too_short": sum(1 for chunk in chunks if chunk.tokens < cfg.min_tokens),
        "too_long": sum(1 for chunk in chunks if chunk.tokens > cfg.max_tokens * 1.1),
        "outside_toc_lines": outside,
    }
    warnings = []
    if len(nodes) < len(doc.entries):
        warnings.append(f"{len(doc.entries) - len(nodes)} mục của mục lục nằm ngoài các trang đã đọc nên chưa có đoạn nội dung.")
    if outside:
        warnings.append(f"{outside} dòng chữ nằm trước mục đầu tiên của mục lục (bìa, lời nói đầu…) nên không thuộc đoạn nào.")
    if warnings:
        summary["warnings"] = warnings
    return summary


def cut_chunks(doc: TocDoc, rows: list[PageRow], cfg: ChunkingConfig, *, document_id: str, document_title: str,
               figure_pages: list[tuple[str, int]], on_progress: OnProgress) -> tuple[list[DocumentChunk], list[dict], dict[str, Any]]:
    """`toc.json` + các trang (đã bỏ trang nhiễu) -> (chunks, danh sách chunk cần soát, summary)."""
    if doc.offset is None:
        raise StageError("Chưa xác định được độ chênh lệch số trang — hãy nhập tay ở bước Mục lục rồi làm lại.")
    # Bước 1: mục lục -> các nút có điểm bắt đầu; thân sách -> các dòng chữ (bỏ trang mục lục)
    nodes = build_toc_nodes(doc, max(row.page for row in rows))
    if not nodes:
        raise StageError("Không mục nào của mục lục nằm trong các trang đã đọc — hãy kiểm tra độ chênh lệch số trang.")
    skip = set(doc.toc_pages)
    units = []
    for row in rows:
        if row.page in skip:
            continue
        for line_number, line in enumerate(row.text.split("\n")):
            units.append((row.page, line_number, line))
    # Bước 2: cắt chunk theo khung mục lục
    on_progress(1, 2, "cắt chunk")
    chunks, outside = build_chunks(nodes, units, cfg, document_id=document_id, document_title=document_title,
                                   printed_offset=doc.offset, figure_pages=figure_pages)
    if not chunks:
        raise StageError("Không tạo được đoạn nào (nội dung sách có thể đang trống).")
    return chunks, build_review(chunks, cfg), summarize_chunks(chunks, nodes, doc, outside, cfg)
