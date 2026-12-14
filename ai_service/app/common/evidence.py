import re

# đủ cho trọn một chunk sách và cho đoạn gom nhiều câu trích từ graph
EVIDENCE_CHARS = 3200
# Model dẫn nguồn dạng [E1] hoặc [E1, E2].
CITE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")


# bỏ các mã trích dẫn không có trong danh sách nguồn
def keep_known_cites(text: str, ids: set[str]) -> str:
    def keep_known(match: re.Match[str]) -> str:
        known = [evidence_id.strip() for evidence_id in match.group(1).split(",") if evidence_id.strip() in ids]
        return f"[{', '.join(known)}]" if known else ""

    return CITE.sub(keep_known, text).strip()


def number_sources(chunk_lists: list[list[dict]]) -> list[dict]:
    # nhiều câu tra trả trùng chunk: giữ một bản để một nguồn chỉ có một số E
    sources: list[dict] = []
    seen: set[str] = set()
    for chunks in chunk_lists:
        for item in chunks:
            key = item["chunk_id"] or item["text"]
            if key in seen:
                continue
            seen.add(key)
            sources.append(
                {
                    "id": f"E{len(sources) + 1}",
                    "title": item["title"],
                    "section": item["section"],
                    "pages": item["pages"],
                    "text": item["text"][:EVIDENCE_CHARS],
                    "document_id": item["document_id"],
                    "chunk_id": item["chunk_id"],
                    "page_start": item["page_start"],
                    "page_end": item["page_end"],
                }
            )
    return sources


def get_cited_ids(text: str) -> set[str]:
    cited: set[str] = set()
    for match in CITE.finditer(text):
        cited.update(evidence_id.strip() for evidence_id in match.group(1).split(","))
    return cited
