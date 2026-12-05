def build_chunks(nodes: list[TocNode], units: list[tuple[int, int, str]], cfg: ChunkingConfig, *, document_id: str, document_title: str,
                 printed_offset: int, figure_pages: list[tuple[str, int]] | None = None) -> tuple[list[DocumentChunk], int]:
    # ...
    regions, outside = split_into_regions(nodes, units)
    chunks: list[DocumentChunk] = []
    for region in regions:
        for group in pack_units(region, cfg):
            # ...
            path = get_common_prefix(paths) if len(paths) > 1 else paths[0]
            text = "\n".join(unit.text for unit in group)
            pages = [unit.page for unit in group]
            first_page, last_page = min(pages), max(pages)
            # ...
            chunks.append(DocumentChunk(
                chunk_id=f"{document_id}:c{seq:05d}", seq=seq, document_id=document_id, text=text,
                # ...
                toc_path=path, toc_node_ids=member_ids, level=first.level,
                # ...
                page_start=first_page, page_end=last_page,
                page_printed_start=first_page - printed_offset, page_printed_end=last_page - printed_offset,
                tokens=est_tokens(text), chars=len(text),
            ))
    return chunks, outside
# ...
def cut_chunks(doc: TocDoc, rows: list[PageRow], cfg: ChunkingConfig, *, document_id: str, document_title: str,
               figure_pages: list[tuple[str, int]], on_progress: OnProgress) -> tuple[list[DocumentChunk], list[dict], dict[str, Any]]:
    # ...
    chunks, outside = build_chunks(nodes, units, cfg, document_id=document_id, document_title=document_title,
                                   printed_offset=doc.offset, figure_pages=figure_pages)
    if not chunks:
        raise StageError("Không tạo được đoạn nào (nội dung sách có thể đang trống).")
    return chunks, build_review(chunks, cfg), summarize_chunks(chunks, nodes, doc, outside, cfg)
