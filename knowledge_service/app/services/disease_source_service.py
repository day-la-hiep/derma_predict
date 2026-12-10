import logging
from typing import Any

from qdrant_client.models import FieldCondition, Filter, MatchAny

from app.config.settings import settings
from app.infra.neo4j_client import Neo4jClient
from app.infra.qdrant_client import QdrantVectorClient

logger = logging.getLogger(__name__)

# Điều trị và lời khuyên trỏ vào bệnh; phân biệt và xét nghiệm đi ra từ bệnh
_FACTS_QUERY = """
MATCH (g:Disease {id: $disease_id})
MATCH (d:Disease)-[:IS_A*0..]->(g)
WITH DISTINCT d
MATCH (d)-[r:TREATS|ADVISED_FOR|DIFFERENTIAL_OF|WORKUP]-(other)
WHERE (type(r) IN ['TREATS', 'ADVISED_FOR'] AND endNode(r) = d) OR (type(r) IN ['DIFFERENTIAL_OF', 'WORKUP'] AND startNode(r) = d)
RETURN type(r) AS relation, r.polarity AS polarity, r.recommend AS recommend,
       r.chunk_id AS chunk_ids, r.doan_trich AS quotes
ORDER BY relation, other.name
"""


def get_fact_label(relation: str, polarity: str | None, recommend: list[str] | None) -> str:
    if relation == "TREATS":
        return "Chống chỉ định" if polarity == "contraindicated" else "Điều trị"
    if relation == "ADVISED_FOR":
        return "Lời khuyên chăm sóc"
    if relation == "DIFFERENTIAL_OF":
        return "Chẩn đoán phân biệt"
    if recommend == ["avoid"]:
        return "Không khuyến cáo xét nghiệm"
    return "Xét nghiệm"


async def get_disease_sources(neo: Neo4jClient, qdrant: QdrantVectorClient, disease_id: str) -> list[dict[str, Any]]:
    """Đoạn sách gắn với bệnh trong graph: payload của chunk, `text` thay bằng các câu trích kèm nhãn."""
    facts = await neo.run(_FACTS_QUERY, disease_id=disease_id)
    lines: dict[str, list[str]] = {}
    for fact in facts:
        label = get_fact_label(fact["relation"], fact["polarity"], fact["recommend"])
        for chunk_id, quote in zip(fact["chunk_ids"] or [], fact["quotes"] or [], strict=True):
            # câu trích đã nêu tên thuốc / bệnh nên không kèm tên node; nhiều node cùng một câu chỉ còn một dòng
            line = f"- {label}: {quote}"
            if line not in lines.setdefault(chunk_id, []):
                lines[chunk_id].append(line)
    if not lines:
        return []
    query_filter = Filter(must=[FieldCondition(key="chunk_id", match=MatchAny(any=list(lines)))])
    payloads = await qdrant.list_payloads(settings.QDRANT_DOCUMENT_COLLECTION, query_filter)
    chunks = {payload["chunk_id"]: payload for payload in payloads}
    missing = [chunk_id for chunk_id in lines if chunk_id not in chunks]
    if missing:
        # sách đã cắt lại sau khi nạp graph thì chunk_id cũ không còn
        logger.warning("Bệnh %s: %d chunk trong graph không còn trong Qdrant: %s", disease_id, len(missing), missing[:5])
    return [{**chunks[chunk_id], "text": "\n".join(texts)} for chunk_id, texts in lines.items() if chunk_id in chunks]
