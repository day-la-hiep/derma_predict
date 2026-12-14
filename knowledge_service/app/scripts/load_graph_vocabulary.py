import re
from typing import LiteralString, cast

from derma_shared.disease_concepts import PREFIX, get_concept_table

from app.infra.neo4j_client import Neo4jClient
from app.pipeline.standard_graph.schema import CORE_RELATIONS, Vocabulary
from app.services.standard_graph_service import ensure_graph_id_constraints

# Nhãn đã bỏ tiền tố graph và được ghép trực tiếp vào Cypher.
_KIND = re.compile(r"^[A-Z][A-Za-z]+$")


async def load_vocabulary(neo: Neo4jClient, terms: list[dict]) -> dict[str, int]:
    """MERGE term vào graph theo id: node có sẵn giữ cạnh tri thức, cập nhật tên, đồng nghĩa, mã chuẩn, nguồn theo bảng; không xoá node nào."""
    ensure_graph_id_constraints(neo, {t["kind"] for t in terms})
    counts: dict[str, int] = {}
    for kind in sorted({t["kind"] for t in terms}):
        if not _KIND.match(kind):
            raise ValueError(f"kind không hợp lệ: {kind}")
        rows = [{"id": t["id"], "name": t.get("name_vi") or t.get("name_en") or t["id"], "name_en": t.get("name_en") or "",
                 "synonyms": sorted({s for s in t.get("synonyms", []) if s}), "source": t.get("source") or "",
                 "standard_ids": t.get("standard_ids") or [], "disease_kind": t.get("disease_kind"),
                 "icd10_source": t.get("icd10_source"), "icd10_match": t.get("icd10_match"),
                 "aspect": t.get("aspect")}
                for t in terms if t["kind"] == kind]
        query = cast(LiteralString, f"""
            UNWIND $rows AS row
            MERGE (n:{kind} {{id: row.id}})
            ON CREATE SET n.disease_kind = row.disease_kind
            SET n.name = row.name, n.name_en = row.name_en, n.synonyms = [s IN row.synonyms WHERE s <> n.name], n.standard_ids = row.standard_ids, n.source = row.source,
                n.icd10_source = row.icd10_source, n.icd10_match = row.icd10_match, n.aspect = row.aspect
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


def get_disease_tree(disease_ids: set[str]) -> tuple[list[dict], list[dict]]:
    """Nút ngoài scope cần cho cây bệnh (tổ tiên của bệnh trong scope, nút nhãn CNN trỏ tới) và mọi cạnh IS_A con → cha giữa các nút đó."""
    table = get_concept_table()
    wanted = set(disease_ids)
    for disease_id in disease_ids:
        wanted |= {PREFIX + parent for parent in table.get_ancestors(disease_id.removeprefix(PREFIX))}
    for concept in table.concepts.values():
        if concept.cnn_classes:
            # nhãn CNN là nhóm hoặc bệnh chung; phải có nút để so với ứng viên graph qua IS_A
            wanted.add(PREFIX + concept.concept_id)
            wanted |= {PREFIX + parent for parent in table.get_ancestors(concept.concept_id)}

    nodes: list[dict] = []
    edges: list[dict] = []
    for disease_id in sorted(wanted):
        concept = table.get(disease_id)
        if concept is None:
            continue
        if disease_id not in disease_ids:
            nodes.append({"id": disease_id, "kind": "Disease", "name_vi": concept.name_vi, "name_en": concept.name_en,
                          "synonyms": [*concept.synonyms_vi, *concept.synonyms_en], "disease_kind": concept.kind,
                          "source": "Bảng bệnh chuẩn (derma_shared/data/disease_concepts.json)"})
        if concept.parent and PREFIX + concept.parent in wanted:
            edges.append({"source": disease_id, "relation": "IS_A", "target": PREFIX + concept.parent, "nguon": "bang_benh"})
    return nodes, edges


async def load_values(neo: Neo4jClient, values: Vocabulary) -> None:
    """Nạp bộ thuật ngữ: value, bệnh trong scope kèm cây nhóm bệnh (IS_A), cha của value (IS_A, vị trí PART_OF)."""
    terms = [t.model_dump() for t in values.terms]
    relations = []
    for term in values.terms:
        if term.parent:
            relation = "PART_OF" if term.kind == "BodySite" else "IS_A"
            relations.append({"source": term.id, "relation": relation, "target": term.parent, "nguon": "tu_vung"})
    for disease in values.diseases:
        terms.append({**disease.model_dump(), "kind": "Disease", "source": disease.source or "Bảng bệnh chuẩn (derma_shared/data/disease_concepts.json)"})
    tree_nodes, tree_edges = get_disease_tree({disease.id for disease in values.diseases})
    terms += tree_nodes
    relations += tree_edges
    print("node", await load_vocabulary(neo, terms))
    print("cạnh cấu trúc", await load_relations(neo, relations, {t["id"]: t["kind"] for t in terms}))
