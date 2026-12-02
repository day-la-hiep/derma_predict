def merge_edge_properties(existing: dict | None, properties: dict, evidence: list[dict]) -> dict:
    """Cạnh đã có giữ nguyên chứng cứ cũ, chỉ nối thêm đoạn trích mới (bỏ trùng theo sách, trang, đoạn trích)."""
    old = existing or {}
    if old.get("polarity") and properties.get("polarity") and old["polarity"] != properties["polarity"]:
        raise ValueError(f"Cạnh đã có trong graph với polarity khác: {old['polarity']} ≠ {properties['polarity']}")
    pairs = list(zip(old.get("sach", []), old.get("trang_goc", []), old.get("doan_trich", []), strict=True))
    for item in evidence:
        pair = (item["title"], item["original_page"], item["quote"])
        if pair not in pairs:
            pairs.append(pair)
    merged = {**old, **properties}
    # graph business lưu chứng cứ thành ba mảng song song
    merged["sach"] = [title for title, _, _ in pairs]
    merged["trang_goc"] = [page for _, page, _ in pairs]
    merged["doan_trich"] = [quote for _, _, quote in pairs]
    return merged

# ...

class DocumentGraphService:
    # ...
    @staticmethod
    def publish_approved(state: dict, values: Vocabulary) -> None:
        # ...
        async def publish() -> None:
            neo = Neo4jClient.from_settings()
            try:
                await load_values(neo, values)
                errors = state.setdefault("publication_errors", {})

                def write_batch(items: list[dict]) -> None:
                    # Lô lỗi thì chia đôi tới khi còn một mục, để một candidate hỏng không chặn cả lô.
                    try:
                        publish_release(neo, build_release([{**book, "candidates": items}]))
                    except ValueError as exc:
                        if len(items) == 1:
                            errors[items[0]["id"]] = str(exc)
                            return
                        middle = len(items) // 2
                        write_batch(items[:middle])
                        write_batch(items[middle:])
                    else:
                        for item in items:
                            published.add(item["id"])
                            errors.pop(item["id"], None)

                write_batch(pending)
            finally:
                state["published_ids"] = sorted(published)
                # ...
