def split_into_regions(nodes: list[TocNode], units: list[tuple[int, int, str]]) -> tuple[list[list[ChunkUnit]], int]:
    """Gom các dòng trong units thành vùng theo mốc của nodes. Mỗi vùng chứa các ChunkUnit. Trả thêm số dòng nội dung trước mốc đầu tiên."""
    starts = [(node.page, node.line) for node in nodes]
    heading_lines = {(node.page, node.line) for node in nodes if node.anchored}  # dòng tiêu đề đã neo: chính tiêu đề, không phải thân

    regions: list[list[ChunkUnit]] = []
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
        if node_index != last_node_index:  # vào một mục mới: mở vùng mới, tiêu đề của mục mở đầu phần chữ
            regions.append([ChunkUnit(node=node, page=page, text="#" * (node.level + 1) + " " + node.title, heading=True)])
            last_node_index = node_index
        regions[-1].append(ChunkUnit(node=node, page=page, text=text, heading=False))
    return regions, outside
