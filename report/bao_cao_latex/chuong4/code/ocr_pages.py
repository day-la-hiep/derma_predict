OCR_CONCURRENCY = 4  # số đợt trang gọi OCR cùng lúc; thời gian chủ yếu là chờ API nên chạy song song
# ...
async def extract_pages(pdf: Path, ext: ExtractionConfig, convert: Convert, *, document_id: str = "", pages_opt: object = None,
                        on_progress: OnProgress = _noop_progress,
                        on_log: OnLog = lambda _msg: None) -> tuple[list[PageRow], list[FigureDraft], dict]:
    """PDF -> (các dòng `pages.jsonl`, danh sách hình, summary)."""
    from pypdf import PdfReader

    total = len(PdfReader(str(pdf)).pages)
    first, last = _page_range(pages_opt, total)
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
    # ...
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
