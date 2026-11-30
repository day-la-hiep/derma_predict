import re
from typing import LiteralString, cast

from app.infra.neo4j_client import Neo4jClient
from app.pipeline.standard_graph.schema import CORE_RELATIONS, Vocabulary
from app.services.standard_graph_service import ensure_graph_id_constraints

# Nhãn đã bỏ tiền tố graph và được ghép trực tiếp vào Cypher.
_KIND = re.compile(r"^[A-Z][A-Za-z]+$")


async def load_vocabulary(neo: Neo4jClient, terms: list[dict]) -> dict[str, int]:
    """MERGE term vào graph theo id: node có sẵn giữ tên và cạnh tri thức, cập nhật đồng nghĩa, mã chuẩn, nguồn theo bảng; không xoá node nào."""
    ensure_graph_id_constraints(neo, {t["kind"] for t in terms})
    counts: dict[str, int] = {}
    for kind in sorted({t["kind"] for t in terms}):
        if not _KIND.match(kind):
            raise ValueError(f"kind không hợp lệ: {kind}")
        rows = [{"id": t["id"], "name": t.get("name_vi") or t.get("name_en") or t["id"], "name_en": t.get("name_en") or "",
                 "synonyms": sorted({s for s in t.get("synonyms", []) if s}), "source": t.get("source") or "",
                 "standard_ids": t.get("standard_ids") or [], "disease_kind": t.get("disease_kind"),
                 "icd10_source": t.get("icd10_source"), "icd10_match": t.get("icd10_match")}
                for t in terms if t["kind"] == kind]
        query = cast(LiteralString, f"""
            UNWIND $rows AS row
            MERGE (n:{kind} {{id: row.id}})
            ON CREATE SET n.name = row.name, n.name_en = row.name_en, n.disease_kind = row.disease_kind
            SET n.synonyms = [s IN row.synonyms WHERE s <> n.name], n.standard_ids = row.standard_ids, n.source = row.source,
                n.icd10_source = row.icd10_source, n.icd10_match = row.icd10_match
            RETURN count(n) AS n
        """)
        counts[kind] = (await neo.run(query, rows=rows))[0]["n"]
    return counts


def get_relation_rows(relations: list[dict], kind_of: dict[str, str]) -> dict[tuple[str, str, str], list[dict]]:
    """Cạnh cấu trúc (cây vị trí PART_OF, nhóm–thể bệnh IS_A) theo nhóm (nhãn nguồn, quan hệ, nhãn đích); chặn cạnh ngoài schema core."""
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for rel in relations:
        left, right = kind_of.get(rel["source"]), kind_of.get(rel["target"])
        endpoints = CORE_RELATIONS.get(rel["relation"])
        if not left or not right or not endpoints or left not in endpoints[0] or right not in endpoints[1]:
            raise ValueError(f"Cạnh ngoài schema core hoặc thiếu node trong bảng: {rel}")
        groups.setdefault((left, rel["relation"], right), []).append({"source": rel["source"], "target": rel["target"], "nguon": rel["nguon"]})
    return groups


async def load_relations(neo: Neo4jClient, relations: list[dict], kind_of: dict[str, str]) -> int:
    count = 0
    for (left, relation, right), rows in sorted(get_relation_rows(relations, kind_of).items()):
        # Không có đoạn sách: `nguon` ghi bảng sinh ra cạnh để phân biệt với cạnh trích từ sách
        query = cast(LiteralString, f"""
            UNWIND $rows AS row
            MATCH (a:{left} {{id: row.source}}), (b:{right} {{id: row.target}})
            MERGE (a)-[r:{relation}]->(b) SET r.nguon = row.nguon
            RETURN count(r) AS n
        """)
        count += (await neo.run(query, rows=rows))[0]["n"]
    return count


async def load_values(neo: Neo4jClient, values: Vocabulary) -> None:
    """Nạp graph-values.json: value, bệnh trong scope, cây vị trí PART_OF và cạnh IS_A thể → bệnh."""
    terms = [t.model_dump() for t in values.terms]
    relations = []
    for term in values.terms:
        if term.parent:
            relations.append({"source": term.id, "relation": "PART_OF", "target": term.parent, "nguon": "tu_vung"})
    for disease in values.diseases:
        terms.append({**disease.model_dump(), "kind": "Disease", "source": "Bảng bệnh chuẩn (derma_shared/data/disease_concepts.json)"})
        if disease.parent:
            relations.append({"source": disease.id, "relation": "IS_A", "target": disease.parent, "nguon": "bang_benh"})
    print("node", await load_vocabulary(neo, terms))
    print("cạnh cấu trúc", await load_relations(neo, relations, {t["id"]: t["kind"] for t in terms}))
