from typing import Any

from derma_shared.disease_concepts import exact_key, normalize_name
from qdrant_client.models import FieldCondition, Filter, MatchAny

from app.config.settings import settings
from app.infra.neo4j_client import Neo4jClient
from app.infra.qdrant_client import QdrantVectorClient
from app.services.core_prediction_service import load_value_nodes

# Đoạn sách nằm trên cạnh: cạnh chạm thẳng nút khớp, hoặc cạnh của biểu hiện tổn thương thuộc bệnh / loại tổn thương khớp
_CHUNKS_QUERY = """
MATCH (n) WHERE n.id IN $ids
CALL (n) {
  MATCH (n)-[r]-() RETURN r
  UNION
  MATCH (n)-[:HAS_LESION]->(:DiseaseLesion)-[r]->() RETURN r
  UNION
  MATCH (n)<-[:OF_TYPE]-(:DiseaseLesion)<-[r:HAS_LESION]-() RETURN r
}
WITH n, r WHERE r.chunk_id IS NOT NULL
RETURN n.id AS id, r.chunk_id AS chunk_ids
"""


def find_node_ids(terms: list[str], rows: list[dict[str, Any]]) -> dict[str, str]:
    """id nút → thuật ngữ khớp; khớp nguyên dấu trước, không có mới bỏ dấu."""
    matched: dict[str, str] = {}
    for term in terms:
        for get_key in (exact_key, normalize_name):
            key = get_key(term)
            ids = [row["id"] for row in rows if key and any(name and get_key(name) == key for name in row["names"])]
            if ids:
                matched.update(dict.fromkeys(ids, term))
                break
    return matched


def rank_chunk_ids(rows: list[dict[str, Any]], matched: dict[str, str], limit: int) -> list[str]:
    """Đoạn chạm nhiều thuật ngữ của câu hỏi đứng trước, sau đó đến đoạn mang nhiều quan hệ."""
    terms: dict[str, set[str]] = {}
    facts: dict[str, int] = {}
    for row in rows:
        for chunk_id in row["chunk_ids"]:
            terms.setdefault(chunk_id, set()).add(matched[row["id"]])
            facts[chunk_id] = facts.get(chunk_id, 0) + 1
    ranked = sorted(terms, key=lambda chunk_id: (-len(terms[chunk_id]), -facts[chunk_id], chunk_id))
    return ranked[:limit]


async def search_graph_chunks(neo: Neo4jClient, qdrant: QdrantVectorClient, terms: list[str], limit: int) -> list[dict[str, Any]]:
    matched = find_node_ids(terms, await load_value_nodes(neo))
    if not matched:
        return []
    chunk_ids = rank_chunk_ids(await neo.run(_CHUNKS_QUERY, ids=list(matched)), matched, limit)
    if not chunk_ids:
        return []
    query_filter = Filter(must=[FieldCondition(key="chunk_id", match=MatchAny(any=chunk_ids))])
    payloads = await qdrant.list_payloads(settings.QDRANT_DOCUMENT_COLLECTION, query_filter)
    chunks = {payload["chunk_id"]: payload for payload in payloads}
    return [chunks[chunk_id] for chunk_id in chunk_ids if chunk_id in chunks]
