def resolve_graph_candidate(draft: Draft, chunk: Chunk, diseases: dict[str, dict], index: TermIndex) -> dict:
    """Kiểm câu trích và schema rồi đổi ref tạm thành ID node; còn thuật ngữ chưa khớp duy nhất thì trả `unresolved` kèm draft."""
    quote = " ".join(draft.quote.split())
    if quote not in chunk.text:
        raise ValueError("Đoạn dẫn không xuất hiện nguyên văn trong chunk")
    types = {node.ref: node.kind for node in draft.nodes}
    if len(types) != len(draft.nodes):
        raise ValueError("Ref thực thể bị trùng")

    connected, relation_counts, outgoing, child_criteria = index_edges(draft, types)
    resolved, unresolved = resolve_nodes(draft, chunk, diseases, index, types, relation_counts, outgoing, child_criteria)
    check_terms_in_quote(draft, resolved, quote)
    check_connected(draft, chunk, resolved, connected, types)
    if unresolved:
        return {"quote": quote, "unresolved": unresolved, "draft": draft.model_dump()}

    assign_pattern_ids(draft, resolved, outgoing, child_criteria)
    # ...

# ...
        elif node.kind in ATOM_TYPES and node.term:
            matches = index.lookup(node.kind, node.term)
            if len(matches) == 1:
                resolved[node.ref] = index.node(next(iter(matches)))
            else:
                unresolved.append({"ref": node.ref, "kind": node.kind, "text": node.term, "term_en": node.term_en,
                                   "matches": sorted(matches)})
        # ...
