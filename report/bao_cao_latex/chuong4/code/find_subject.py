# ...
def find_subject(path: list[str], names: dict[str, set[str]]) -> str | None:
    """Bệnh chủ thể = mục gần nhất (từ mục của chunk đi ngược lên gốc) có tiêu đề khớp đúng một bệnh."""
    for title in reversed(path):
        for key in get_title_keys(title):
            ids = names.get(key)
            if not ids:
                continue
            if len(ids) == 1:
                return next(iter(ids))
            logger.warning("Tiêu đề %r khớp nhiều bệnh %s: không chọn bệnh chủ thể", title, sorted(ids))
            return None
    return None
# ...
