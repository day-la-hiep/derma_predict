def resolve_graph_candidate(draft: Draft, chunk: Chunk, diseases: dict[str, dict], index: TermIndex,
                            more_quotes: list[str] | None = None) -> dict:
    """Kiểm câu trích và schema rồi đổi ref tạm thành ID node; còn thuật ngữ chưa khớp duy nhất thì trả `unresolved` kèm draft."""
    quote = " ".join(draft.quote.split())
    if quote not in chunk.text:
        raise ValueError(f"Câu trích không khớp nguyên văn với đoạn sách {chunk.id}: LLM chép sai chữ hoặc diễn đạt lại, nên không truy được nguồn")
    # ref là mã tạm LLM đặt cho node trong một mục để cạnh trỏ tới; hai node cùng ref thì cạnh không biết nối node nào
    types = {node.ref: node.kind for node in draft.nodes}
    if len(types) != len(draft.nodes):
        raise ValueError("Hai node trong mục dùng cùng một ref nên cạnh không xác định được node đích: mỗi node cần một ref riêng")

    connected, relation_counts, outgoing = index_edges(draft, types)
    resolved, unresolved = resolve_nodes(draft, chunk, diseases, index, types, relation_counts, outgoing)
    # thuật ngữ có thể nằm ở đoạn trích thêm (vd tiêu đề nhóm "Phòng tái phát:")
    check_terms_in_quote(draft, resolved, " ".join([quote, *(more_quotes or [])]))
    # ...
    base = {"quote": quote, "mentions": mentions, "draft": draft.model_dump()}
    if unresolved:
        return {**base, "unresolved": unresolved}

# ...
        elif node.kind in ATOM_TYPES and node.term:
            matches = index.lookup(node.kind, node.term)
            if len(matches) == 1:
                resolved[node.ref] = index.node(next(iter(matches)))
            else:
                unresolved.append({"ref": node.ref, "kind": node.kind, "text": node.term, "term_en": node.term_en,
                                   "matches": sorted(matches)})
        else:
            raise ValueError(f"Loại hoặc tên thực thể không hợp lệ: {node.kind}")
