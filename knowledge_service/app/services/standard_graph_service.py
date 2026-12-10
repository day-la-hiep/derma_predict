import json
import logging
import re
from collections import Counter, defaultdict, deque
from collections.abc import Iterable
from typing import LiteralString, cast


from app.infra.neo4j_client import Neo4jClient
from app.pipeline.standard_graph.consolidate import LIST_EDGE_FIELDS, get_cited_text, merge_texts
from app.pipeline.standard_graph.schema import ACYCLIC_RELATIONS, ATOM_TYPES, CORE_RELATIONS, CORE_TYPES, PATTERNS

logger = logging.getLogger(__name__)


def validate_acyclic(edges: Iterable[dict]) -> None:
    adjacency: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for edge in edges:
        if edge["relation"] in ACYCLIC_RELATIONS:
            adjacency[edge["relation"]][edge["source"]].add(edge["target"])
    for relation, links in adjacency.items():
        # thuật toán Kahn: còn node không bóc được thì có vòng
        indegree: Counter[str] = Counter({source: 0 for source in links})
        for targets in links.values():
            indegree.update(targets)
        pending = deque(node for node, count in indegree.items() if count == 0)
        visited = 0
        while pending:
            source = pending.popleft()
            visited += 1
            for target in links.get(source, ()):
                indegree[target] -= 1
                if indegree[target] == 0:
                    pending.append(target)
        if visited != len(indegree):
            raise ValueError(f"Quan hệ {relation} tạo vòng")


# Nhãn ghép vào Cypher nên chỉ nhận chữ cái; không có gì khác lọt vào câu lệnh
_KIND = re.compile(r"^[A-Z][A-Za-z]+$")
# Trường làm việc của release, không thuộc node nghiệp vụ (tên hiển thị gom vào `name`)
_RELEASE_NODE_KEYS = {"kind", "status", "release_id", "name_vi", "label_vi", "synonyms"}


def ensure_graph_id_constraints(neo: Neo4jClient, kinds: set[str]) -> None:
    """Mỗi nhãn graph một constraint id duy nhất: cạnh bệnh nhân, nạp từ vựng và publish đều MERGE theo id."""
    labels = {r["label"] for r in neo.run_sync("CALL db.labels() YIELD label RETURN label")}
    for kind in sorted(kinds | (labels & (ATOM_TYPES | PATTERNS))):  # nhãn bệnh nhân (Patient, Pt*) có constraint riêng
        if not _KIND.match(kind):
            raise ValueError(f"kind không hợp lệ: {kind}")
        neo.run_sync(cast(LiteralString, f"CREATE CONSTRAINT {kind.lower()}_id IF NOT EXISTS FOR (n:{kind}) REQUIRE n.id IS UNIQUE"))


def to_business_node(node: dict) -> dict:
    props = {key: value for key, value in node.items() if key not in _RELEASE_NODE_KEYS | {"evidence", "definitions"} and value != []}
    # Neo4j không lưu được mảng object; giữ nguyên provenance dưới dạng JSON để không mất nguồn chuẩn.
    if node.get("evidence"):
        props["evidence_json"] = json.dumps(node["evidence"], ensure_ascii=False, sort_keys=True)
    if node.get("definitions"):
        props["definitions_json"] = json.dumps(node["definitions"], ensure_ascii=False, sort_keys=True)
    props["name"] = node.get("name") or node.get("name_vi") or node.get("label_vi") or node.get("name_en") or node["kind"]
    return props


def merge_edge_properties(existing: dict | None, properties: dict, evidence: list[dict]) -> dict:
    """Cạnh đã có giữ nguyên chứng cứ cũ, chỉ nối thêm đoạn trích mới (bỏ trùng theo sách, trang, đoạn trích)."""
    old = existing or {}
    if old.get("polarity") and properties.get("polarity") and old["polarity"] != properties["polarity"]:
        raise ValueError(f"Cạnh đã có trong graph với polarity khác: {old['polarity']} ≠ {properties['polarity']}")
    pairs = list(zip(old.get("sach", []), old.get("trang_goc", []), old.get("doan_trich", []), strict=True))
    # cạnh nạp trước khi lưu chunk_id để trống; Neo4j không nhận null trong mảng
    chunk_ids = list(old.get("chunk_id") or [""] * len(pairs))
    for item in evidence:
        pair = (item["title"], item["original_page"], get_cited_text(item))
        if pair not in pairs:
            pairs.append(pair)
            chunk_ids.append(item.get("chunk_id") or "")
        else:
            index = pairs.index(pair)
            chunk_ids[index] = chunk_ids[index] or item.get("chunk_id") or ""
    merged = {**old, **properties}
    # tần suất / phác đồ từ lần nạp trước / sách khác không bị bản mới ghi đè
    for field in LIST_EDGE_FIELDS:
        values = merge_texts(old.get(field), properties.get(field))
        if values:
            merged[field] = values
    # graph business lưu chứng cứ thành bốn mảng song song
    merged["sach"] = [title for title, _, _ in pairs]
    merged["trang_goc"] = [page for _, page, _ in pairs]
    merged["doan_trich"] = [quote for _, _, quote in pairs]
    merged["chunk_id"] = chunk_ids
    return merged


def publish_release(neo: Neo4jClient, release: dict) -> dict[str, int]:
    """Ghi release đã duyệt vào graph business: chỉ MERGE theo id, cạnh theo (nguồn, quan hệ, đích), không xoá gì."""
    kinds = {row["kind"] for row in release["nodes"]}
    if kinds - CORE_TYPES or {row["relation"] for row in release["edges"]} - CORE_RELATIONS.keys():
        raise ValueError("Node hoặc cạnh ngoài schema core")
    validate_acyclic(release["edges"])
    kind_of = {row["id"]: row["kind"] for row in release["nodes"]}
    evidence = {row["candidate_id"]: row for row in release["evidence"]}
    ensure_graph_id_constraints(neo, kinds)
    statements: list[tuple[LiteralString, dict]] = []
    for kind in sorted(kinds):
        rows = [to_business_node(row) for row in release["nodes"] if row["kind"] == kind]
        # node có sẵn (từ vựng hoặc lần publish trước) giữ tên và đồng nghĩa đã duyệt
        statements.append((cast(LiteralString,
            f"UNWIND $rows AS row MERGE (n:{kind} {{id: row.id}}) "
            "ON CREATE SET n += row ON MATCH SET n += row{.*, name: n.name}"
        ), {"rows": rows}))
    groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for edge in release["edges"]:
        groups[(kind_of[edge["source"]], edge["relation"], kind_of[edge["target"]])].append(edge)
    count = conflicts = 0
    for (left, relation, right), edges in sorted(groups.items()):
        match = f"UNWIND $rows AS row MATCH (a:{left} {{id: row.source}})-[r:{relation}]->(b:{right} {{id: row.target}}) "
        endpoints = [{"source": edge["source"], "target": edge["target"]} for edge in edges]
        existing_rows = neo.run_sync(
            cast(LiteralString, match + "RETURN row.source AS source, row.target AS target, properties(r) AS props"), rows=endpoints)
        existing = {(row["source"], row["target"]): row["props"] for row in existing_rows}
        # Hai cạnh cùng đầu mút khác thuộc tính (vd laterality) gộp câu trích vào nhau, không ghi đè nhau
        merged: dict[tuple[str, str], dict] = {}
        for edge in edges:
            key = (edge["source"], edge["target"])
            edge_evidence = [evidence[candidate_id] for candidate_id in edge["evidence_ids"]]
            try:
                merged[key] = merge_edge_properties(merged.get(key, existing.get(key)), edge["properties"], edge_evidence)
            except ValueError as exc:
                # trái polarity với cạnh đã nạp (sách khác / lần nạp trước): bỏ riêng cạnh này để người duyệt xem, không chặn cả sách
                logger.warning("Bỏ cạnh %s -%s-> %s: %s", edge["source"], relation, edge["target"], exc)
                conflicts += 1
        rows = [{"source": source, "target": target, "properties": properties} for (source, target), properties in merged.items()]
        statements.append((cast(LiteralString,
            f"UNWIND $rows AS row MATCH (a:{left} {{id: row.source}}), (b:{right} {{id: row.target}}) "
            f"MERGE (a)-[r:{relation}]->(b) SET r = row.properties"
        ), {"rows": rows}))
        count += len(rows)
    neo.write_sync(statements)
    return {"nodes": len(release["nodes"]), "edges": count, **({"conflicts": conflicts} if conflicts else {})}


def disease_profile(neo: Neo4jClient, disease_id: str) -> dict:
    """Các cạnh graph đi ra từ bệnh (tới 2 bước, vd bệnh → biểu hiện → tổn thương) kèm chứng cứ trên cạnh."""
    edges = neo.run_sync(
        "MATCH path = (:Disease {id: $disease_id})-[*1..2]->() "
        "WHERE all(n IN nodes(path) WHERE any(l IN labels(n) WHERE l STARTS WITH 'graph')) "
        "UNWIND relationships(path) AS r WITH DISTINCT r "
        "RETURN startNode(r).id AS source, type(r) AS relation, endNode(r).id AS target, properties(r) AS properties "
        "ORDER BY source, relation, target",
        disease_id=disease_id,
    )
    return {"disease_id": disease_id, "edges": edges}
