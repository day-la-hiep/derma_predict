"""Tìm value ứng viên và chuẩn bị đề xuất cho các thuật ngữ chưa khớp."""
import asyncio
import json
import logging
from pathlib import Path

from app.config.settings import settings
from app.infra.llm_client import LLMClient, LLMError
from app.pipeline.standard_graph.extract import TermIndex
from app.pipeline.standard_graph.prompt import SUGGEST_PROMPT
from app.pipeline.standard_graph.reconcile import (
    build_name_index, check_suggestion, collect_unresolved, fill_term_en_async, rank_lexical, rrf,
)
from app.pipeline.standard_graph.schema import Vocabulary

logger = logging.getLogger(__name__)
SEED = Path(__file__).resolve().parents[2] / "graph_seed"
TERMS_COLLECTION = "derma_graph_terms"
CATALOG = SEED / "sources" / "catalog.jsonl"


def read_catalog(*, optional: bool = False) -> list[dict]:
    if optional and not CATALOG.exists():
        return []
    if not CATALOG.exists():
        raise FileNotFoundError(f"Thiếu {CATALOG}: chạy build_graph_values catalog trước")
    return [json.loads(line) for line in CATALOG.read_text(encoding="utf-8").splitlines()]


def get_term_rows(values: Vocabulary, catalog: list[dict]) -> list[dict]:
    """Value đang có và catalog cùng một dạng dòng; `key` phân biệt vì value có thể dùng mã HPO làm ID."""
    active = [{"key": f"active|{t.id}", "id": t.id, "source": "active", "kinds": [t.kind], "name": t.name_vi,
               "synonyms": [t.name_en, *t.synonyms], "active": True} for t in values.terms]
    return active + [{**r, "key": f"{r['source']}|{r['id']}", "active": False} for r in catalog]


def index_terms(values: Vocabulary, catalog: list[dict]) -> None:
    """Embed value đang có + HPO/UBERON của catalog vào Qdrant; chỉ embed dòng mới hoặc đổi chữ nên chạy lại rẻ."""
    from qdrant_client.models import PointStruct

    from app.infra.embedding_client import EmbeddingClient
    from app.infra.qdrant_client import QdrantVectorClient, get_point_id

    qdrant = QdrantVectorClient.from_settings()
    qdrant.ensure_collection_sync(TERMS_COLLECTION, settings.EMBEDDING_DIM, keyword_index_fields=("kinds",))
    known: dict[str, str] = {}
    offset = None
    while True:
        points, offset = qdrant.sync_client.scroll(TERMS_COLLECTION, limit=2048, offset=offset, with_payload=["key", "text"])
        known.update({p.payload["key"]: p.payload["text"] for p in points if p.payload})
        if offset is None:
            break
    # DrugBank chỉ so tên (fuzzy): tên thuốc ít đồng nghĩa theo nghĩa, embed 4,5 nghìn tên không đáng
    rows = [r for r in get_term_rows(values, catalog) if r["source"] != "DrugBank"]
    for row in rows:
        row["text"] = " | ".join(dict.fromkeys([row["name"], *row["synonyms"]]))
    todo = [r for r in rows if known.get(r["key"]) != r["text"]]
    embedder = EmbeddingClient()
    for i in range(0, len(todo), 256):
        batch = todo[i:i + 256]
        vectors, _, _ = embedder.embed([r["text"] for r in batch])
        qdrant.upsert_points_sync(TERMS_COLLECTION, [PointStruct(id=get_point_id(r["key"]), vector=v, payload=r)
                                                     for r, v in zip(batch, vectors, strict=True)])
        print(f"index-terms: {min(i + 256, len(todo))}/{len(todo)}", flush=True)
    print(f"{TERMS_COLLECTION}: {len(rows)} dòng, embed mới {len(todo)}")


def suggest_terms(
    book: dict, values: Vocabulary, llm: LLMClient, catalog: list[dict], *, merge_translations: bool = True,
) -> list[dict]:
    """Chuẩn bị đề xuất để người duyệt quyết định trước khi sửa bộ value.

    Args:
        book: Kết quả trích của sách có các candidate chưa khớp.
        values: Bộ value hiện dùng.
        llm: Client điền tên Anh và đề xuất action.
        catalog: Các mục tham khảo có thể dùng cho value mới.
        merge_translations: Cho phép gộp cách gọi khác nhau theo tên Anh.

    Returns:
        Danh sách cụm cùng ứng viên, action đề xuất và kết quả kiểm tra.
    """
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    from app.infra.embedding_client import EmbeddingClient
    from app.infra.qdrant_client import QdrantVectorClient

    index = TermIndex(values)
    async def translate():
        async with llm.json_session(timeout=settings.GRAPH_LLM_TIMEOUT_SECONDS, concurrency=settings.GRAPH_LLM_CONCURRENCY) as call:
            await fill_term_en_async(book["candidates"], call, concurrency=settings.GRAPH_LLM_CONCURRENCY)
        return collect_unresolved(book["candidates"], merge_translations=merge_translations)

    if not any(row["status"] == "unresolved" and row.get("decision") != "rejected" for row in book["candidates"]):
        return []
    clusters = asyncio.run(translate())
    rows = {r["key"]: r for r in get_term_rows(values, catalog)}
    names = build_name_index(list(rows.values()))
    qdrant, embedder = QdrantVectorClient.from_settings(), EmbeddingClient()
    queries = [[c["term_en"] or c["texts"][0], c["texts"][0]] for c in clusters]
    vectors = embedder.embed_term_queries([q for pair in queries for q in pair])
    for i, cluster in enumerate(clusters):
        kind_filter = Filter(must=[FieldCondition(key="kinds", match=MatchValue(value=cluster["kind"]))])
        semantic = [[str(p.payload["key"]) for p in qdrant.sync_client.query_points(
            TERMS_COLLECTION, query=v, query_filter=kind_filter, limit=5, with_payload=["key"]).points if p.payload]
            for v in vectors[2 * i:2 * i + 2]]
        lexical = rank_lexical([*cluster["texts"], cluster["term_en"]], names[cluster["kind"]])
        cluster["candidates"] = [{"id": rows[k]["id"], "name": rows[k]["name"], "synonyms": rows[k]["synonyms"][:4],
                                  "source": rows[k]["source"], "active": rows[k]["active"], "ambiguous": rows[k].get("ambiguous", False)}
                                 for k in [key for key in rrf([lexical, *semantic]) if key in rows][:5]]
    async def propose() -> dict[str, dict]:
        gate = asyncio.Semaphore(settings.GRAPH_LLM_CONCURRENCY)
        async with llm.json_session(timeout=settings.GRAPH_LLM_TIMEOUT_SECONDS, concurrency=settings.GRAPH_LLM_CONCURRENCY) as call:
            async def run_batch(i: int) -> dict[str, dict]:
                batch = clusters[i:i + 15]
                try:
                    async with gate:
                        raw = await call(SUGGEST_PROMPT, json.dumps({"clusters": [
                            {k: c[k] for k in ("key", "kind", "texts", "term_en", "candidates")} |
                            {"examples": [e["quote"] for e in c["examples"]]} for c in batch
                        ]}, ensure_ascii=False))
                except LLMError as exc:
                    logger.warning("Lô đề xuất %d lỗi LLM, để người duyệt tự chọn: %s", i // 15 + 1, exc)
                    return {}
                offered = {c["key"] for c in batch}
                rows = {item["key"]: item for item in raw.get("items", []) if
                        isinstance(item, dict) and isinstance(item.get("key"), str) and item["key"] in offered
                        } if isinstance(raw, dict) and isinstance(raw.get("items"), list) else {}
                if missing := offered - rows.keys():
                    logger.warning("Lô đề xuất %d thiếu %d cụm", i // 15 + 1, len(missing))
                return rows

            results = await asyncio.gather(*(run_batch(i) for i in range(0, len(clusters), 15)))
            return {key: item for result in results for key, item in result.items()}

    decided = asyncio.run(propose())
    out = []
    for cluster in clusters:
        pick = decided.get(cluster["key"], {})
        item = {**cluster, **{k: pick.get(k, d) for k, d in (("action", "reject"), ("target", ""), ("code", ""), ("name_vi", ""),
                                                             ("name_en", ""), ("compose", []), ("reason", ""))}}
        if not pick:
            item["reason"] = "LLM không trả đề xuất cho cụm này"
        item["error"] = check_suggestion(item, index)
        out.append({**item, "accept": False})
    return out
