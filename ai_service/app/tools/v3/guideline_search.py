import asyncio
import logging
import math
import time
from typing import Any

from derma_shared.disease_concepts import PREFIX, get_concept_table, normalize_name

from app.deps import get_knowledge_client
from app.state.v3.facts import Fact
from app.tools.hybrid_retrieval.corpus import Corpus
from app.tools.hybrid_retrieval.fusion import book_result
from app.tools.hybrid_retrieval.pipeline import POOL, HybridResult, rank_candidates, run_hybrid

SYMPTOM_POOL = 20
DISEASE_TOP = 4
MENTIONED_WEIGHT = 0.3
RRF_K = 60
# Ngưỡng điểm reranker gắn với model (settings.RERANKER_MODEL): đổi model thì đo lại. Đo 2026-11-22 trên 122 cặp (đoạn, fact)
# LLM đánh có ích / 900 cặp "không nói tới": voyage rerank-2.5-lite ở 0.42 giữ 90% / 72%, ngang qwen3-reranker-8b ở 0.3 (98% / 72%).
SYMPTOM_RELEVANCE_MIN = 0.42
# Tra theo ô (bệnh, fact): số đoạn giữ, điểm reranker tối thiểu, số ứng viên mỗi tập (bệnh chính / nhắc tới) đem rerank.
# Ứng viên 20 → 10: chỉ giữ 2 đoạn nên 10 ứng viên đầu (theo hybrid) đủ; reranker tính tiền theo token gửi đi.
FACT_TOP = 2
# tên ngắn hơn (vd "lupus" vẫn đủ, "acne" 4 ký tự) dễ khớp nhầm từ thường khi dò tên bệnh trong chữ của đoạn
MIN_MENTION_CHARS = 4
FACT_RELEVANCE_MIN = 0.42
FACT_CANDIDATES = 10
logger = logging.getLogger(__name__)
# Cache kết quả tra trong tiến trình: cùng (query, bệnh) lặp lại giữa các lượt và giữa các ca (vd "psoriasis pruritus").
# shortcut: kho sách đổi (pipeline index lại) thì kết quả cũ còn sống tối đa _CACHE_TTL giây; cần chính xác ngay thì gọi clear_search_cache().
_CACHE_TTL = 600
_CACHE_MAX = 4096
_cache: dict[tuple[Any, ...], tuple[float, list[dict[str, Any]]]] = {}


def get_cached(key: tuple[Any, ...]) -> list[dict[str, Any]] | None:
    hit = _cache.get(key)
    if hit is None or time.monotonic() - hit[0] > _CACHE_TTL:
        return None
    return list(hit[1])


def put_cached(key: tuple[Any, ...], value: list[dict[str, Any]]) -> None:
    if len(_cache) >= _CACHE_MAX:
        _cache.pop(next(iter(_cache)))
    _cache[key] = (time.monotonic(), list(value))


def clear_search_cache() -> None:
    _cache.clear()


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


def get_search_ids(disease_id: str) -> list[str]:
    """Bệnh chuẩn → các concept lọc đoạn sách (bệnh + thể con; thể con + bệnh cha), cùng dạng "disease:<id>" như payload Qdrant."""
    return [f"{PREFIX}{cid}" for cid in get_concept_table().get_search_ids(disease_id)]


def get_disease_role(chunk: dict[str, Any], disease_id: str) -> str | None:
    ids = set(get_search_ids(disease_id))
    if ids & set(chunk.get("primary_disease_ids") or []):
        return "primary"
    if ids & set(chunk.get("mentioned_disease_ids") or []):
        return "mentioned"
    return None


def to_disease_chunk(chunk: dict[str, Any], disease_id: str, role: str, query: str = "", scope: str = "row",
                     fact_keys: list[str] | None = None) -> dict[str, Any]:
    """`scope`: row = đối chiếu với mọi fact của bệnh (tra theo bệnh / query mơ hồ); cell = chỉ các fact trong `fact_keys` (tra theo ô)."""
    return {"chunk_id": chunk["_id"], "disease_id": disease_id, "text": chunk.get("text", ""), "section": chunk.get("section", ""),
            "pages": chunk.get("pages", ""), "title": chunk.get("title", ""), "score": chunk.get("score"), "disease_role": role,
            "query": query, "scope": scope, "fact_keys": fact_keys or [],
            # bệnh khác mà đoạn nhắc tới: nguồn gợi ý có căn cứ khi reflect sửa danh sách giả thuyết
            "mentioned_disease_ids": list(chunk.get("primary_disease_ids") or []) + list(chunk.get("mentioned_disease_ids") or [])}


def get_relevant(result: HybridResult, min_score: float | None) -> list[dict[str, Any]]:
    if min_score is None:
        return result.ranked
    if not result.reranked:
        logger.warning("guideline_search: reranker không dùng được, không lọc được độ liên quan cho '%s'", result.bm25_query[:80])
        return result.ranked
    return [chunk for chunk in result.ranked if float(chunk.get("score") or 0) >= min_score]


async def search_guideline(query: str, disease_ids: list[str] | None = None, top: int = DISEASE_TOP,
                           min_score: float | None = None, candidates: int = POOL) -> list[dict[str, Any]]:
    """Có `disease_ids`: ưu tiên chunk mà một trong các bệnh là bệnh chính, thiếu mới lấy chunk nhắc tới; rỗng: tìm tự do cả sách.
    `min_score`: bỏ chunk có điểm reranker thấp hơn (lọc đoạn không liên quan ngay từ lúc tra); `candidates`: số ứng viên mỗi tập đem rerank."""
    key = ("guideline", query, tuple(sorted(disease_ids or [])), top, min_score, candidates)
    if (cached := get_cached(key)) is not None:
        return cached
    no_graph = lambda _e, _n: asyncio.sleep(0, [])  # noqa: E731
    if not disease_ids:
        result = await run_hybrid(query, corpus=GUIDELINE_CORPUS, entities_fn=_no_entities, graph_fn=no_graph)
        found = get_relevant(result, min_score)[:top]
    else:
        found = await _search_by_fields(query, disease_ids, top, min_score, no_graph, candidates)
    put_cached(key, found)
    return found


async def _get_filtered_pool(field: str, disease_ids: list[str]) -> list[dict[str, Any]]:
    # cùng bộ lọc bệnh bị gọi lại cho mọi query của bệnh đó (tổng quan + từng fact): lấy một lần, dùng lại
    key = ("filtered", field, tuple(sorted(disease_ids)))
    if (cached := get_cached(key)) is not None:
        return cached
    pool = await get_knowledge_client().search_filtered({field: list(disease_ids)}, POOL + 1)
    put_cached(key, pool)
    return pool


async def _search_by_fields(query: str, disease_ids: list[str], top: int, min_score: float | None, no_graph: Any,
                            limit: int = POOL) -> list[dict[str, Any]]:
    kc = get_knowledge_client()
    no_rerank = lambda _q, _p: asyncio.sleep(0, None)  # noqa: E731
    by_field: dict[str, list[dict[str, Any]]] = {}
    for field in ("primary_disease_ids", "mentioned_disease_ids"):
        any_of = {field: list(disease_ids)}
        # lấy trước tập đã lọc: vừa số ứng viên (≤ limit) thì đưa thẳng làm ứng viên, khỏi gọi embedding qua OpenRouter
        # (semantic / BM25 trong tập nhỏ cũng chỉ trả lại đúng tập đó; đo 2026-11-21: mỗi bệnh ≤ 10 chunk primary);
        # tập lớn hơn (kho sách lớn lên) thì vẫn lọc rồi hybrid để chọn ứng viên trước khi rerank
        pool = await _get_filtered_pool(field, disease_ids)
        if not pool:
            continue
        if len(pool) <= limit:
            semantic_fn = lambda _q, _n, chunks=pool: asyncio.sleep(0, chunks)  # noqa: E731
            bm25_fn = lambda _q, _n: asyncio.sleep(0, [])  # noqa: E731
        else:
            semantic_fn = lambda q, n, filters=any_of: kc.search_semantic(q, n, any_of=filters)  # noqa: E731
            bm25_fn = lambda q, n, filters=any_of: kc.search_bm25(q, n, any_of=filters)  # noqa: E731
        # chỉ chọn ứng viên; rerank gộp một lần cho cả hai tập bên dưới
        result = await run_hybrid(query, corpus=GUIDELINE_CORPUS, entities_fn=_no_entities, graph_fn=no_graph,
                                  semantic_fn=semantic_fn, bm25_fn=bm25_fn, rerank_fn=no_rerank)
        by_field[field] = result.candidates[:limit]
    primary_ids = {c["_id"] for c in by_field.get("primary_disease_ids", [])}
    candidates = by_field.get("primary_disease_ids", []) + [c for c in by_field.get("mentioned_disease_ids", []) if c["_id"] not in primary_ids]
    if not candidates:
        return []
    # một lời gọi rerank cho cả đoạn bệnh chính lẫn đoạn nhắc tới (trước đây tối đa 2 lời gọi); điểm từng đoạn không phụ thuộc lô
    ranked = await rank_candidates(query, candidates)
    if ranked is None:
        logger.warning("guideline_search: reranker không dùng được, không lọc được độ liên quan cho '%s'", query[:80])
        ranked = candidates
    elif min_score is not None:
        ranked = [c for c in ranked if float(c.get("score") or 0) >= min_score]
    # giữ thứ tự ưu tiên cũ: đoạn bệnh chính trước, thiếu mới lấy đoạn nhắc tới
    ordered = [c for c in ranked if c["_id"] in primary_ids] + [c for c in ranked if c["_id"] not in primary_ids]
    return ordered[:top]


async def search_by_disease(disease_id: str, name: str, *, aspects: tuple[str, ...] = ASPECTS) -> list[dict[str, Any]]:
    """Mỗi aspect một query "<tên bệnh> <aspect>" lọc theo bệnh; mỗi chunk giữ vai trò và id để reflect đối chiếu."""
    seen: set[str] = set()
    chunks: list[dict[str, Any]] = []
    queries = [f"{name} {a}" for a in aspects]
    ids = get_search_ids(disease_id)
    for query, ranked in zip(queries, await asyncio.gather(*(search_guideline(q, ids) for q in queries)), strict=True):
        for c in ranked:
            if c["_id"] not in seen:
                seen.add(c["_id"])
                chunks.append(to_disease_chunk(c, disease_id, get_disease_role(c, disease_id) or "mentioned", query=query))
    return chunks


def get_disease_names(disease_id: str, name: str) -> list[str]:
    """Tên để nhận ra bệnh trong chữ của đoạn: tên giả thuyết + tên / synonym tiếng Anh của bảng bệnh chuẩn (bệnh và các thể con)."""
    table = get_concept_table()
    names = {name}
    for cid in table.get_search_ids(disease_id):
        if c := table.get(cid):
            names |= {c.name_en, *c.synonyms_en}
    return sorted({normalize_name(n) for n in names if len(normalize_name(n)) >= MIN_MENTION_CHARS})


def mentions_disease(text: str, names: list[str]) -> bool:
    padded = f" {normalize_name(text)} "
    return any(f" {n} " in padded for n in names)


async def search_by_name_mention(query: str, disease_id: str, name: str) -> list[dict[str, Any]]:
    """Dự phòng khi tra có lọc không ra đoạn: tìm cả sách nhưng chỉ nhận đoạn mà CHỮ nhắc tên bệnh
    (đoạn chưa gắn nhãn / gắn sai nhãn bệnh vô hình với bộ lọc: ~7% chunk không nhãn, sách ĐH Y Dược 32%)."""
    key = ("mention", query, disease_id)
    if (cached := get_cached(key)) is not None:
        return cached
    no_graph = lambda _e, _n: asyncio.sleep(0, [])  # noqa: E731
    no_rerank = lambda _q, _p: asyncio.sleep(0, None)  # noqa: E731
    result = await run_hybrid(query, corpus=GUIDELINE_CORPUS, entities_fn=_no_entities, graph_fn=no_graph, rerank_fn=no_rerank)
    names = get_disease_names(disease_id, name)
    # lọc theo tên TRƯỚC khi rerank: chỉ trả tiền rerank cho đoạn có thể dùng làm bằng chứng của bệnh này
    candidates = [c for c in result.candidates if mentions_disease(str(c.get("text") or c.get("_passage") or ""), names)][:FACT_CANDIDATES]
    found: list[dict[str, Any]] = []
    if candidates:
        ranked = await rank_candidates(query, candidates)
        if ranked is None:
            logger.warning("guideline_search: reranker không dùng được, bỏ đoạn dự phòng cho '%s'", query[:80])
        else:
            found = [c for c in ranked if float(c.get("score") or 0) >= FACT_RELEVANCE_MIN][:FACT_TOP]
    put_cached(key, found)
    return found


async def search_by_fact(disease_id: str, name: str, fact_key: str, term: str) -> list[dict[str, Any]]:
    """Tra riêng ô (bệnh, fact): query "<tên bệnh> <dấu hiệu>" lọc theo bệnh, chỉ giữ đoạn đủ liên quan; đoạn chỉ đối chiếu với fact đó.
    Lọc không ra đoạn nào thì tìm cả sách, nhận đoạn có chữ nhắc tên bệnh."""
    query = f"{name} {term}"
    found = await search_guideline(query, get_search_ids(disease_id), top=FACT_TOP, min_score=FACT_RELEVANCE_MIN, candidates=FACT_CANDIDATES)
    if not found:
        found = await search_by_name_mention(query, disease_id, name)
    return [to_disease_chunk(c, disease_id, get_disease_role(c, disease_id) or "mentioned", query=query, scope="cell", fact_keys=[fact_key])
            for c in found]
