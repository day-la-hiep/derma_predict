def find_subject(path: list[str], names: dict[str, set[str]], diseases: dict[str, dict]) -> str | None:
    """Bệnh chủ thể = mục gần nhất (từ mục của chunk đi ngược lên gốc) có tiêu đề nêu đúng một bệnh."""
    for title in reversed(path):
        ids = match_title(title, names)
        if not ids:
            continue
        if len(ids) == 1:
            return to_scope_subject(next(iter(ids)), diseases)
        logger.warning("Tiêu đề %r khớp nhiều bệnh %s: không chọn bệnh chủ thể", title, sorted(ids))
        return None
    return None

