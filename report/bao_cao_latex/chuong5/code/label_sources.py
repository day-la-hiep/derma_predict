def add_book_items(record: SourceRecord, graph_quotes: list[str], items_by_chunk: dict[str, EvidenceItem]) -> list[EvidenceItem]:
    """Chunk sách của một lần tra; chunk đã có E# (lần tra trước lấy ra) chỉ ghi thêm lần tra, không trả lại."""
    new_items: list[EvidenceItem] = []
    for rank, chunk in enumerate(record.data.get("chunks", []), 1):
        chunk_id = str(chunk.get("chunk_id"))
        ref = CallRef(call=record.call, rank=rank)
        if chunk_id in items_by_chunk:
            items_by_chunk[chunk_id].calls.append(ref)
            continue
        text = str(chunk.get("text", ""))
        squashed = squash(text)
        is_graph_anchor = any(quote and quote in squashed for quote in graph_quotes)
        item = EvidenceItem(
            source="hybrid_search", key=chunk_id, title=str(chunk.get("title", "")), pages=str(chunk.get("pages", "")),
            text=f"[{chunk.get('section', '')}] {text[:TEXT_LIMIT]}", calls=[ref], graph_anchor=is_graph_anchor,
        )
        items_by_chunk[chunk_id] = item
        new_items.append(item)
    return new_items
# ...
def build_evidence(state: PreDiagnosisState) -> list[EvidenceItem]:
# ...
    items.extend(build_cnn_items(state.get("cnn_scores", [])))
    for number, item in enumerate(items, 1):
        item.id = f"E{number}"
    return items
