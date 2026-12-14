# bỏ các mã trích dẫn không có trong danh sách nguồn
def keep_known_cites(text: str, ids: set[str]) -> str:
    def keep_known(match: re.Match[str]) -> str:
        known = [evidence_id.strip() for evidence_id in match.group(1).split(",") if evidence_id.strip() in ids]
        return f"[{', '.join(known)}]" if known else ""

    return CITE.sub(keep_known, text).strip()
