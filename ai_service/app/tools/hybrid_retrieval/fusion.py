from typing import Any

_RRF_K = 60  # hằng số chuẩn của RRF: giảm ảnh hưởng chênh lệch thứ hạng ở đầu danh sách
_KG_FALLBACK_SLOTS = 2  # khi không rerank được, vẫn dành chỗ cho câu KG trong top_k


def rrf(*rankings: list[str]) -> dict[str, float]:
    """Điểm RRF theo id"""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (_RRF_K + rank)
    return scores


def merge_by_id(
    semantic: list[dict[str, Any]], bm25: list[dict[str, Any]], graph: list[dict[str, Any]], limit: int, id_key: str = "chunk_id"
) -> list[dict[str, Any]]:
    """Payload của ba nhánh, khử trùng theo `id_key`, xếp theo điểm RRF giảm dần, lấy `limit` đầu."""
    legs = [semantic, bm25, graph]
    payload_by_id: dict[str, dict[str, Any]] = {}
    rankings: list[list[str]] = []
    for leg in legs:
        ranking: list[str] = []
        for payload in leg:
            payload_id = str(payload.get(id_key))
            payload_by_id.setdefault(payload_id, payload)
            ranking.append(payload_id)
        rankings.append(ranking)

    scores = rrf(*rankings)
    best_ids = sorted(scores, key=lambda payload_id: scores[payload_id], reverse=True)[:limit]
    return [payload_by_id[payload_id] for payload_id in best_ids]


def get_section_path(payload: dict[str, Any]) -> str:
    path = payload.get("toc_path")
    if isinstance(path, list):
        return " > ".join(str(part) for part in path if part)
    return str(path or "")


def get_page_label(payload: dict[str, Any]) -> str:
    # ưu tiên số trang in trên sách (người đọc đối chiếu được), không có thì dùng trang PDF
    start = payload.get("page_printed_start") or payload.get("page_start")
    end = payload.get("page_printed_end") or payload.get("page_end")
    if not start:
        return ""
    return f"tr.{start}" if not end or end == start else f"tr.{start}-{end}"


def book_result(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": "book",
        "title": payload.get("document_title") or payload.get("document_id") or "?",
        "section": get_section_path(payload),
        "pages": get_page_label(payload),
        # truy vết về tài liệu gốc: id đoạn + khoảng trang PDF (khác với trang in ở `pages`)
        "document_id": payload.get("document_id"),
        "chunk_id": payload.get("chunk_id"),
        "page_start": payload.get("page_start"),
        "page_end": payload.get("page_end"),
        "text": payload.get("text", ""),
    }


def fallback_top(candidates: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """Khi không rerank được: giữ thứ tự RRF của đoạn sách, nhưng dành vài chỗ cho câu KG để không bị loại hết khỏi top_k."""
    books = [c for c in candidates if c["source"] == "book"]
    facts = [c for c in candidates if c["source"] == "kg"]
    kg_slots = min(_KG_FALLBACK_SLOTS, len(facts), top_k // 2)
    return books[: top_k - kg_slots] + facts[:kg_slots]
