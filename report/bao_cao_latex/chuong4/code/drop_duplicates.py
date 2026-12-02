def get_signature(row: dict) -> frozenset[tuple[str, str, str]]:
    # node mẫu đổi thành "P" để hai biểu hiện cùng thành phần so được với nhau dù ID băm khác (vd thêm thuộc tính)
    def name(ident: str) -> str:
        return "P" if ident.startswith("pattern:") else ident
    return frozenset((name(edge["source"]), edge["relation"], name(edge["target"])) for edge in row["edges"])


def drop_duplicate_candidates(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    """Bỏ candidate nằm gọn trong candidate khác cùng chunk: câu trích chứa trong câu kia và dữ kiện là tập con."""
    kept: list[dict] = []
    dropped: list[dict] = []
    # mục nhiều dữ kiện xét trước để mục nhỏ hơn rơi vào; cùng cỡ thì giữ mục đến trước (lượt đầu)
    for row in sorted(candidates, key=lambda row: -len(row["edges"])):
        quote, signature = get_row_quote(row), get_signature(row)
        twin = next((other for other in kept if other["source"]["chunk_id"] == row["source"]["chunk_id"]
                     and quote in get_row_quote(other) and signature <= get_signature(other)), None)
        if twin is None:
            kept.append(row)
        else:
            dropped.append({"id": row["id"], "duplicate_of": twin["id"], "quote": quote})
    return kept, dropped
