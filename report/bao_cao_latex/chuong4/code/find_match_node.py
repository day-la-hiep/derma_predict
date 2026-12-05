def find_node(role: str, texts: tuple[str, ...], index: dict[tuple[str, str], set[str]]) -> str | None:
    # Khớp nguyên dấu trước: khoá bỏ dấu gộp "mông" với "móng".
    for text in texts:
        node_ids = index.get((role, "=" + exact_key(text)))
        if not node_ids:
            node_ids = index.get((role, normalize_name(text)))
        if not node_ids:
            continue
        if len(node_ids) > 1:
            return None
        return next(iter(node_ids))
    return None
