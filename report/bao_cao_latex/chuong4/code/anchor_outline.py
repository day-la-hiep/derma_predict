def find_title_line(title_key: str, lines_by_page: dict[int, list[str]], pages: list[int], after: tuple[int, int]) -> tuple[int, int] | None:
    """Dòng đầu tiên sau `after` bắt đầu bằng tiêu đề (đã chuẩn hoá), xét lần lượt các trang `pages`."""
    for page in pages:
        for line_index, line in enumerate(lines_by_page.get(page, [])):
            # khớp đầu dòng: tiêu đề hay dính liền nội dung, vd "a) Chẩn đoán xác định: chủ yếu dựa vào lâm sàng"
            if (page, line_index) > after and (line == title_key or line.startswith(title_key + " ")):
                return page, line_index
    return None
# ...
