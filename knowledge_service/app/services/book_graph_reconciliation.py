import asyncio
import json
import logging
from collections import defaultdict
from pathlib import Path

from derma_shared.disease_concepts import normalize_name

from app.config.settings import settings
from app.infra.llm_client import LLMClient, LLMError
from app.pipeline.standard_graph.extract import TermIndex
from app.pipeline.standard_graph.prompt import SUGGEST_PROMPT
from app.pipeline.standard_graph.reference import load_reference, search_reference
from app.pipeline.standard_graph.reconcile import (
    build_name_index, check_suggestion, collect_unresolved, fill_term_en_async, rank_lexical, rrf,
)
from app.pipeline.standard_graph.schema import Vocabulary

logger = logging.getLogger(__name__)
SEED = Path(__file__).resolve().parents[2] / "graph_seed"
TERMS_COLLECTION = "derma_graph_terms"
_SUGGEST_BATCH = 15
_REFERENCE_CANDIDATES = 5
_EMBED_BATCH = 256
# Trường đề xuất LLM trả về và giá trị khi LLM bỏ trống.
_SUGGESTION_DEFAULTS = (("action", "insufficient"), ("target", ""), ("code", ""), ("name_vi", ""), ("name_en", ""), ("aspect", ""), ("organ", ""),
                        ("compose", []), ("reason", ""))


def get_term_rows(values: Vocabulary) -> list[dict]:
    rows: list[dict] = []
    for term in values.terms:
        rows.append({"key": f"active|{term.id}", "id": term.id, "source": "active", "kinds": [term.kind], "name": term.name_vi,
                     "synonyms": [term.name_en, *term.synonyms], "active": True,
                     "definitions": [d for d in [term.definition_vi, term.definition_en, *[item.text for item in term.definitions]] if d]})
    return rows


def index_terms(values: Vocabulary) -> None:
    """Embed value đang có vào Qdrant; chỉ embed dòng mới hoặc đổi chữ nên chạy lại rẻ."""
    from qdrant_client.models import PointStruct

    from app.infra.embedding_client import EmbeddingClient
    from app.infra.qdrant_client import QdrantVectorClient, get_point_id

    qdrant = QdrantVectorClient.from_settings()
    qdrant.ensure_collection_sync(TERMS_COLLECTION, settings.EMBEDDING_DIM, keyword_index_fields=("kinds",))
    embedded_text_by_key: dict[str, str] = {}
    offset = None
    while True:
        points, offset = qdrant.sync_client.scroll(TERMS_COLLECTION, limit=2048, offset=offset, with_payload=["key", "text"])
        for point in points:
            if point.payload:
                embedded_text_by_key[point.payload["key"]] = point.payload["text"]
        if offset is None:
            break

    rows = get_term_rows(values)
    for row in rows:
        row["text"] = " | ".join(dict.fromkeys([row["name"], *row["synonyms"]]))
    changed_rows = [row for row in rows if embedded_text_by_key.get(row["key"]) != row["text"]]
    # value đã bỏ khỏi bộ thuật ngữ mà còn trong Qdrant thì Reconciliation sẽ đề xuất đồng nghĩa trỏ tới value không tồn tại
    stale_keys = set(embedded_text_by_key) - {row["key"] for row in rows}
    if stale_keys:
        qdrant.sync_client.delete(TERMS_COLLECTION, points_selector=[get_point_id(key) for key in stale_keys])
        logger.warning("Xoá %d dòng %s của value không còn trong bộ thuật ngữ", len(stale_keys), TERMS_COLLECTION)

    embedder = EmbeddingClient()
    for start in range(0, len(changed_rows), _EMBED_BATCH):
        batch = changed_rows[start:start + _EMBED_BATCH]
        vectors, _, _ = embedder.embed([row["text"] for row in batch])
        points = [PointStruct(id=get_point_id(row["key"]), vector=vector, payload=row) for row, vector in zip(batch, vectors, strict=True)]
        qdrant.upsert_points_sync(TERMS_COLLECTION, points)
        print(f"index-terms: {min(start + _EMBED_BATCH, len(changed_rows))}/{len(changed_rows)}", flush=True)
    print(f"{TERMS_COLLECTION}: {len(rows)} dòng, embed mới {len(changed_rows)}")


def suggest_terms(
    book: dict, values: Vocabulary, llm: LLMClient, *, merge_translations: bool = True,
) -> list[dict]:
    """Chuẩn bị đề xuất để người duyệt quyết định trước khi sửa bộ value."""
    from qdrant_client.models import ExtendedPointId, Filter, HasIdCondition

    from app.infra.embedding_client import EmbeddingClient
    from app.infra.qdrant_client import QdrantVectorClient, get_point_id

    index = TermIndex(values)
    candidates = book["candidates"]
    if not any(item["status"] == "unresolved" and item.get("decision") != "rejected" for item in candidates):
        return []

    async def fill_english_names() -> None:
        async with llm.json_session(timeout=settings.GRAPH_LLM_TIMEOUT_SECONDS, concurrency=settings.GRAPH_LLM_CONCURRENCY) as call:
            await fill_term_en_async(candidates, call, concurrency=settings.GRAPH_LLM_CONCURRENCY)

    asyncio.run(fill_english_names())
    # Các lần lặp của cùng một cách gọi có thể dùng chung kết quả tra cứu.
    unmatched_groups = collect_unresolved(candidates, merge_translations=merge_translations)

    reference = read_reference_or_empty()
    rows = {row["key"]: row for row in get_term_rows(values)}
    names_by_kind = build_name_index(list(rows.values()))
    # chỉ tra các điểm của bộ value hiện dùng, kể cả khi Qdrant còn điểm cũ
    ids_by_kind: dict[str, list[ExtendedPointId]] = defaultdict(list)
    for row in rows.values():
        for kind in row["kinds"]:
            ids_by_kind[kind].append(get_point_id(row["key"]))
    qdrant = QdrantVectorClient.from_settings()
    query_texts = []
    for group in unmatched_groups:
        original_name = group["texts"][0]
        query_texts.extend([group["term_en"] or original_name, original_name])
    query_vectors = EmbeddingClient().embed_term_queries(query_texts)

    for position, group in enumerate(unmatched_groups):
        kind = group["kind"]
        lexical_rank = rank_lexical([*group["texts"], group["term_en"]], names_by_kind.get(kind, {}))
        semantic_ranks = []
        if ids_by_kind[kind]:
            kind_filter = Filter(must=HasIdCondition(has_id=ids_by_kind[kind]))
            for vector in query_vectors[2 * position:2 * position + 2]:
                matches = qdrant.sync_client.query_points(
                    TERMS_COLLECTION, query=vector, query_filter=kind_filter, limit=5, with_payload=["key"],
                ).points
                semantic_ranks.append([str(point.payload["key"]) for point in matches if point.payload])
        ranked_keys = rrf([lexical_rank, *semantic_ranks])
        candidate_keys = [key for key in ranked_keys if key in rows][:5]
        group["candidates"] = []
        for key in candidate_keys:
            row = rows[key]
            group["candidates"].append({
                "id": row["id"], "name": row["name"], "synonyms": row["synonyms"][:4],
                "source": row["source"], "active": row["active"], "ambiguous": row.get("ambiguous", False),
                "definitions": row.get("definitions", []),
            })
        group["candidates"] += find_reference_candidates(group, reference)

    proposal_by_key = asyncio.run(propose_suggestions(llm, unmatched_groups))
    suggestions: list[dict] = []
    for group in unmatched_groups:
        proposal = proposal_by_key.get(group["key"], {})
        item = dict(group)
        for field, default in _SUGGESTION_DEFAULTS:
            item[field] = proposal.get(field, default)
        if not proposal:
            item["reason"] = "LLM không trả đề xuất cho cụm này"
        item["error"] = check_suggestion(item, index)
        suggestions.append({**item, "accept": False})
    return suggestions


def read_reference_or_empty() -> tuple[list[dict], dict]:
    try:
        return load_reference()
    except FileNotFoundError as exc:
        # thiếu Reference vẫn đề xuất được với value đang có, chỉ là không có mã chuẩn để chọn
        logger.warning("Bỏ qua Reference Vocabulary khi đề xuất thuật ngữ: %s", exc)
        return [], {}


def find_reference_candidates(group: dict, reference: tuple[list[dict], dict]) -> list[dict]:
    """Mục của nguồn chuẩn (SNOMED VN, HPO, ILDS…) cùng loại, để LLM và người duyệt gắn mã cho value mới."""
    rows, index = reference
    # tên tiếng Anh trước: bản dịch SNOMED VN lệch thuật ngữ da liễu ở vài chỗ ("sẩn" không ra Papule)
    queries = list(dict.fromkeys(filter(None, [group["term_en"], *group["texts"][:2]])))
    found: dict[str, dict] = {}
    for text in queries:
        for row in search_reference(index, rows, group["kind"], text, limit=_REFERENCE_CANDIDATES):
            found.setdefault(row["id"], row)
    # mục trùng tên với một cách gọi đứng trước mục gần đúng, kể cả khi nó tới từ truy vấn sau
    query_keys = {normalize_name(text) for text in queries}
    ranked = sorted(found.values(), key=lambda row: (
        not query_keys & names_of_reference_row(row),
        group["kind"] in ("Lesion", "Descriptor") and row["source"] != "ILDS",
    ))
    candidates = []
    for row in ranked[:_REFERENCE_CANDIDATES]:
        synonyms = [name for name in (row["label_vi"], *row["synonyms_en"]) if name][:4]
        candidates.append({"id": row["id"], "name": row["label_en"] or row["label_vi"], "synonyms": synonyms,
                           "source": row["source"], "active": False, "ambiguous": row["ambiguous"]})
    return candidates


def names_of_reference_row(row: dict) -> set[str]:
    texts = [row["label_en"], row["label_vi"], *row["synonyms_en"], *row["synonyms_vi"]]
    return {normalize_name(text) for text in texts if text}


async def propose_suggestions(llm: LLMClient, groups: list[dict]) -> dict[str, dict]:
    """LLM đề xuất cách xử lý từng cụm (theo lô); lô lỗi thì bỏ qua, người duyệt tự chọn."""
    gate = asyncio.Semaphore(settings.GRAPH_LLM_CONCURRENCY)
    async with llm.json_session(timeout=settings.GRAPH_LLM_TIMEOUT_SECONDS, concurrency=settings.GRAPH_LLM_CONCURRENCY) as call:
        async def propose_batch(start: int) -> dict[str, dict]:
            batch = groups[start:start + _SUGGEST_BATCH]
            batch_number = start // _SUGGEST_BATCH + 1
            clusters = []
            for group in batch:
                cluster = {key: group[key] for key in ("key", "kind", "texts", "term_en", "candidates")}
                cluster["examples"] = [example["quote"] for example in group["examples"]]
                clusters.append(cluster)
            try:
                async with gate:
                    llm_output = await call(SUGGEST_PROMPT, json.dumps({"clusters": clusters}, ensure_ascii=False))
            except LLMError as exc:
                logger.warning("Lô đề xuất %d lỗi LLM, để người duyệt tự chọn: %s", batch_number, exc)
                return {}

            offered_keys = {group["key"] for group in batch}
            proposals: dict[str, dict] = {}
            if isinstance(llm_output, dict) and isinstance(llm_output.get("items"), list):
                for item in llm_output["items"]:
                    if isinstance(item, dict) and isinstance(item.get("key"), str) and item["key"] in offered_keys:
                        proposals[item["key"]] = item
            missing_keys = offered_keys - proposals.keys()
            if missing_keys:
                logger.warning("Lô đề xuất %d thiếu %d cụm", batch_number, len(missing_keys))
            return proposals

        batch_results = await asyncio.gather(*(propose_batch(start) for start in range(0, len(groups), _SUGGEST_BATCH)))

    proposal_by_key: dict[str, dict] = {}
    for batch_result in batch_results:
        proposal_by_key.update(batch_result)
    return proposal_by_key
