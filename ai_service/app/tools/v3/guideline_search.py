import asyncio
import logging
import math
from typing import Any

from app.deps import get_knowledge_client
from app.state.v3.facts import Fact
from app.tools.hybrid_retrieval.corpus import Corpus
from app.tools.hybrid_retrieval.fusion import book_result
from app.tools.hybrid_retrieval.pipeline import HybridResult, run_hybrid

SYMPTOM_POOL = 20
DISEASE_TOP = 4
MENTIONED_WEIGHT = 0.3
RRF_K = 60
SYMPTOM_RELEVANCE_MIN = 0.3
# Tra theo ô (bệnh, fact): số đoạn giữ và điểm reranker tối thiểu. shortcut: ngưỡng chọn tay như SYMPTOM_RELEVANCE_MIN, chưa đo trên bộ có nhãn.
FACT_TOP = 2
FACT_RELEVANCE_MIN = 0.3
logger = logging.getLogger(__name__)
# shortcut: chỉ 2 aspect đầu chạy ở khối 2; "warning signs" / "management" để khối kết luận gọi khi cần.
ASPECTS = ("diagnosis", "differential diagnosis")

# `book_result` bỏ khoá lạ: giữ id bệnh để gom điểm theo bệnh.
GUIDELINE_CORPUS = Corpus(
    name="document", id_key="chunk_id",
    to_result=lambda p: {**book_result(p), "primary_disease_ids": p.get("primary_disease_ids") or [], "mentioned_disease_ids": p.get("mentioned_disease_ids") or []},
)


async def _no_entities(_: str) -> list[Any]:
    # Query đã ghép từ tên chuẩn tiếng Anh của fact, không cần thêm lượt LLM trích thực thể để mở rộng BM25.
    return []


def build_symptom_query(facts: list[Fact]) -> str:
    present = [f for f in facts if f.assertion == "present" and f.source != "history"]
    names = list(dict.fromkeys(f.node_name or f.text_en for f in present if f.node_name or f.text_en))
    raw = [f.text for f in present if not (f.node_name or f.text_en)][:4]
    return " ".join([*names, *raw])


def aggregate_by_disease(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Điểm RRF theo thứ hạng chunk, cộng đủ cho bệnh chính của chunk, ×0.3 cho bệnh chỉ được nhắc tới."""
    scores: dict[str, float] = {}
    why: dict[str, list[tuple[float, str]]] = {}
    for rank, chunk in enumerate(chunks, 1):
        base = 1.0 / (RRF_K + rank)
        primary = set(chunk.get("primary_disease_ids") or [])
        mentioned = set(chunk.get("mentioned_disease_ids") or []) - primary
        weighted = [(d, base) for d in sorted(primary)]
        weighted += [(d, base * MENTIONED_WEIGHT) for d in sorted(mentioned)]
        for disease_id, value in weighted:
            # tổng; đổi sang max nếu thấy bệnh có nhiều chunk thắng nhờ số lượng
            scores[disease_id] = scores.get(disease_id, 0.0) + value
            why.setdefault(disease_id, []).append((value, str(chunk.get("chunk_id"))))
    return [
        {"disease_id": d, "name": d, "score": round(s, 5), "why": [c for _, c in sorted(why[d], reverse=True)[:2]]}
        for d, s in sorted(scores.items(), key=lambda x: x[1], reverse=True)
    ]


# Số chunk sách (dùng cho trọng số kiểu IDF) và số bệnh RAG giữ lại trước khi tra thông tin
TOTAL_CHUNKS = 4918
INFO_POOL = 40


def apply_disease_info(scored: list[dict[str, Any]], info: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Bỏ bệnh không phải bệnh da (`:Derma`) và chia điểm theo mức phổ biến trong sách (kiểu IDF), điền tên bệnh.
    Đo thật: node "infectious disease" (432 chunk, không phải bệnh da) lọt giả thuyết; acne (266 chunk, bệnh chính cả một chương)
    đứng đầu RAG ở ca ghẻ và nấm thân vì chunk nào của chương acne lọt top cũng cộng điểm."""
    out: list[dict[str, Any]] = []
    for item in scored:
        meta = info.get(item["disease_id"].split(":", 1)[1])
        if not meta or not meta["derma"]:
            continue
        idf = math.log(1 + TOTAL_CHUNKS / (1 + meta["book_mentions"]))
        out.append({**item, "name": meta["name"], "score": round(item["score"] * idf, 5)})
    return sorted(out, key=lambda x: x["score"], reverse=True)


async def search_by_symptom(facts: list[Fact]) -> list[dict[str, Any]]:
    query = build_symptom_query(facts)
    if not query:
        return []
    result = await run_hybrid(query, corpus=GUIDELINE_CORPUS, entities_fn=_no_entities)
    if not result.reranked:
        logger.warning("guideline_search: không chấm được độ liên quan chunk, bỏ tín hiệu RAG theo triệu chứng")
        return []
    relevant = [chunk for chunk in result.ranked[:SYMPTOM_POOL] if float(chunk.get("score", 0)) >= SYMPTOM_RELEVANCE_MIN]
    scored = aggregate_by_disease(relevant)[:INFO_POOL]
    if not scored:
        return []
    info = await get_knowledge_client().get_disease_info([d["disease_id"].split(":", 1)[1] for d in scored])
    return apply_disease_info(scored, info)


def get_disease_role(chunk: dict[str, Any], disease_id: str) -> str | None:
    if disease_id in (chunk.get("primary_disease_ids") or []):
        return "primary"
    if disease_id in (chunk.get("mentioned_disease_ids") or []):
        return "mentioned"
    return None


def to_disease_chunk(chunk: dict[str, Any], disease_id: str, role: str, query: str = "", scope: str = "row",
                     fact_keys: list[str] | None = None) -> dict[str, Any]:
    """`scope`: row = đối chiếu với mọi fact của bệnh (tra theo bệnh / query mơ hồ); cell = chỉ các fact trong `fact_keys` (tra theo ô)."""
    return {"chunk_id": chunk["_id"], "disease_id": disease_id, "text": chunk.get("text", ""), "section": chunk.get("section", ""),
            "pages": chunk.get("pages", ""), "title": chunk.get("title", ""), "score": chunk.get("score"), "disease_role": role,
            "query": query, "scope": scope, "fact_keys": fact_keys or []}


def get_relevant(result: HybridResult, min_score: float | None) -> list[dict[str, Any]]:
    if min_score is None:
        return result.ranked
    if not result.reranked:
        logger.warning("guideline_search: reranker không dùng được, không lọc được độ liên quan cho '%s'", result.bm25_query[:80])
        return result.ranked
    return [chunk for chunk in result.ranked if float(chunk.get("score") or 0) >= min_score]


async def search_guideline(query: str, disease_ids: list[str] | None = None, top: int = DISEASE_TOP,
                           min_score: float | None = None) -> list[dict[str, Any]]:
    """Có `disease_ids`: ưu tiên chunk mà một trong các bệnh là bệnh chính, thiếu mới lấy chunk nhắc tới; rỗng: tìm tự do cả sách.
    `min_score`: bỏ chunk có điểm reranker thấp hơn (lọc đoạn không liên quan ngay từ lúc tra)."""
    kc = get_knowledge_client()
    no_graph = lambda _e, _n: asyncio.sleep(0, [])  # noqa: E731
    if not disease_ids:
        result = await run_hybrid(query, corpus=GUIDELINE_CORPUS, entities_fn=_no_entities, graph_fn=no_graph)
        return get_relevant(result, min_score)[:top]
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for field in ("primary_disease_ids", "mentioned_disease_ids"):
        any_of = {field: list(disease_ids)}
        result = await run_hybrid(
            query, corpus=GUIDELINE_CORPUS, entities_fn=_no_entities, graph_fn=no_graph,
            semantic_fn=lambda q, n, filters=any_of: kc.search_semantic(q, n, any_of=filters),
            bm25_fn=lambda q, n, filters=any_of: kc.search_bm25(q, n, any_of=filters),
        )
        for chunk in get_relevant(result, min_score):
            if chunk["_id"] not in seen:
                seen.add(chunk["_id"])
                selected.append(chunk)
            if len(selected) >= top:
                return selected
    return selected


async def search_by_disease(disease_id: str, name: str, *, aspects: tuple[str, ...] = ASPECTS) -> list[dict[str, Any]]:
    """Mỗi aspect một query "<tên bệnh> <aspect>" lọc theo bệnh; mỗi chunk giữ vai trò và id để reflect đối chiếu."""
    seen: set[str] = set()
    chunks: list[dict[str, Any]] = []
    queries = [f"{name} {a}" for a in aspects]
    for query, ranked in zip(queries, await asyncio.gather(*(search_guideline(q, [disease_id]) for q in queries)), strict=True):
        for c in ranked:
            if c["_id"] not in seen:
                seen.add(c["_id"])
                chunks.append(to_disease_chunk(c, disease_id, get_disease_role(c, disease_id) or "mentioned", query=query))
    return chunks


async def search_by_fact(disease_id: str, name: str, fact_key: str, term: str) -> list[dict[str, Any]]:
    """Tra riêng ô (bệnh, fact): query "<tên bệnh> <dấu hiệu>" lọc theo bệnh, chỉ giữ đoạn đủ liên quan; đoạn chỉ đối chiếu với fact đó."""
    query = f"{name} {term}"
    found = await search_guideline(query, [disease_id], top=FACT_TOP, min_score=FACT_RELEVANCE_MIN)
    return [to_disease_chunk(c, disease_id, get_disease_role(c, disease_id) or "mentioned", query=query, scope="cell", fact_keys=[fact_key])
            for c in found]
