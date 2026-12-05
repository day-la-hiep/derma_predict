OFFSET_CUTOFF = 0.88  # chặt hơn: dùng để bỏ phiếu độ lệch, một lần khớp sai làm lệch cả sách
MIN_VOTES = 3
# ...
def estimate_offset(rows: list[PageRow], entries: list[TocEntry], skip: set[int]) -> tuple[int | None, dict[str, Any]]:
    """Bỏ phiếu độ lệch. Trả (độ lệch | None, thông tin để hiển thị cho người duyệt)."""
    lines = get_heading_lines(rows, skip)
    if not lines:
        return None, {"matched": 0}
    idx = build_token_index(lines)
    votes: Counter[int] = Counter()
    matched = 0
    for e in entries:
        if e.printed_page is None or e.suspect:
            continue
        tn = norm(e.title)
        if len(tn) < 8:
            continue
        hits = find_matches(tn, lines, idx, OFFSET_CUTOFF)
        if hits and len({p for p, _, _ in hits}) <= 3:  # tên lặp ở nhiều trang (vd nhãn) không đủ tin
            matched += 1
            for p, _, _ in hits:
                votes[p - e.printed_page] += 1
    if not votes:
        return None, {"matched": matched}
    (off, n), *_ = votes.most_common(1)
    total = sum(votes.values())
    info = {"matched": matched, "votes": dict(votes.most_common(5)), "support": n}
    if n < MIN_VOTES or n < 0.4 * total:
        return None, info
    return int(off), info
