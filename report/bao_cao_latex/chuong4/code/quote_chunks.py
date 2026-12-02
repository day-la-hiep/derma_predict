    rows = await neo.run(
        """
        MATCH (n)-[r]-(m) WHERE n.id IN $ids AND r.doan_trich IS NOT NULL AND any(l IN labels(m) WHERE l STARTS WITH 'graph')
        UNWIND r.doan_trich AS quote
        RETURN quote, count(DISTINCT n) AS weight ORDER BY weight DESC, quote LIMIT $lim
        """,
        ids=node_ids, lim=limit,
    )
    return [row["quote"] for row in rows]
# ...
def find_quote_chunks(quotes: list[str], hits: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Mỗi câu trích lấy chunk đầu tiên trong kết quả tra của nó chứa nguyên văn câu đó; câu nằm vắt qua hai chunk thì bỏ."""
    chunk_by_id: dict[str, dict[str, Any]] = {}
    for quote, payloads in zip(quotes, hits, strict=True):
        squashed_quote = squash(quote)
        if not squashed_quote:
            continue
        for payload in payloads:
            if squashed_quote in squash(str(payload.get("text") or "")):
                chunk_by_id.setdefault(str(payload.get("chunk_id")), payload)
                break
    return list(chunk_by_id.values())
