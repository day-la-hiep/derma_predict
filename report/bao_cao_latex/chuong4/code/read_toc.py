def read_toc(rows: list[PageRow], llm: LLMClient, pages_opt: object = None, on_progress: OnProgress = lambda *_: None,
             on_log: OnLog = lambda _msg: None) -> TocAuto:
    """Trang mục lục + chữ trang -> kết quả máy `toc.auto.json` (chưa áp override/độ lệch)."""
    if not rows:
        raise StageError("Chưa có chữ của sách — hãy làm bước Đọc nội dung trước.")
    page_texts = {row.page: row.text for row in rows}
    # ...
    pages, source, reason = _locate_toc_pages(llm, page_texts, pages_opt)
    # ...
    texts = get_page_texts(pages, page_texts)
    # ...
    entries, warnings = parse_entries(llm, texts, on_progress, on_log)
    if not entries:
        raise StageError("AI không đọc ra mục nào từ các trang mục lục.")
    flagged = flag_suspects(entries)
    # ...
    return TocAuto(toc_pages=pages, pages_source=source, entries=entries, meta=TocMeta(warnings=warnings, reason=reason))
