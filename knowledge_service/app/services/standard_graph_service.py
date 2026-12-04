import re
from collections import Counter, defaultdict, deque
from collections.abc import Iterable
from typing import LiteralString, cast


from app.infra.neo4j_client import Neo4jClient
from app.pipeline.document_ingest.textutil import sha
from app.pipeline.standard_graph.extract import canonical
from app.pipeline.standard_graph.schema import ACYCLIC_RELATIONS, ATOM_TYPES, CORE_RELATIONS, CORE_TYPES, PATTERNS, SCHEMA_VERSION


# Trường người duyệt sửa trong file staging, không thuộc nội dung candidate
REVIEW_FIELDS = ("id", "decision")
DECISIONS = ("pending", "approved", "rejected")


def candidate_id(candidate: dict) -> str:
    content = {key: value for key, value in candidate.items() if key not in REVIEW_FIELDS}
    return sha(canonical(content))


def get_approved(staging: dict) -> list[dict]:
    """Candidate đã duyệt trong một file staging; nội dung bị sửa tay sau khi trích thì không nhận."""
    if staging.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("File staging khác phiên bản schema")
    approved = []
    for item in staging["candidates"]:
        if item["id"] != candidate_id(item):
            raise ValueError(f"Candidate {item['id']} đã bị sửa nội dung; chỉ được sửa trường decision")
        if item.get("decision", "pending") not in DECISIONS:
            raise ValueError(f"Candidate {item['id']}: decision chỉ nhận {DECISIONS}")
        if item.get("decision") == "approved":
            if item["status"] != "candidate":
                raise ValueError(f"Candidate {item['id']} chưa map xong ({item['status']}), không duyệt được")
            approved.append(item)
    return approved


def build_release(stagings: list[dict]) -> dict:
    accepted: dict[str, tuple[dict, str]] = {}
    for staging in stagings:
        reviewer = str(staging.get("reviewer") or "").strip()
        approved = get_approved(staging)
        if approved and not reviewer:
            raise ValueError(f"File staging {staging['book']['title']} có candidate approved nhưng chưa ghi reviewer")
        for item in approved:
            accepted.setdefault(item["id"], (item, reviewer))
    if not accepted:
        raise ValueError("Chưa có candidate nào được duyệt (decision = approved)")

    nodes: dict[str, dict] = {}
    edges: dict[str, dict] = {}
    evidence: list[dict] = []
    polarities: dict[tuple[str, str, str], set] = defaultdict(set)
    for item, reviewer in accepted.values():
        evidence.append({
            **item["source"], "candidate_id": item["id"], "quote": item["quote"],
            "reviewer": reviewer, "status": "approved",
        })
        for node in item["nodes"]:
            if node["kind"] not in CORE_TYPES:
                raise ValueError("Loại node ngoài schema core")
            if node["id"] in nodes and nodes[node["id"]] != node:
                raise ValueError(f"Node có hai mô tả: {node['id']}")
            nodes[node["id"]] = node
        for edge in item["edges"]:
            endpoints = CORE_RELATIONS.get(edge["relation"])
            source_id, target_id = edge["source"], edge["target"]
            if not endpoints or nodes[source_id]["kind"] not in endpoints[0] or nodes[target_id]["kind"] not in endpoints[1]:
                raise ValueError("Cạnh ngoài schema core")
            key = (source_id, edge["relation"], target_id)
            polarity = edge["properties"].get("polarity")
            if polarity is not None:
                polarities[key].add(polarity)
                if len(polarities[key]) > 1:
                    raise ValueError(f"Giải quyết claim trái polarity trước khi nạp: {key}")
            edge_id = sha(canonical(edge))
            if edge_id not in edges:
                edges[edge_id] = {**edge, "id": edge_id, "evidence_ids": []}
            edges[edge_id]["evidence_ids"].append(item["id"])

    validate_acyclic(edges.values())
    return {"nodes": list(nodes.values()), "edges": list(edges.values()), "evidence": evidence}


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
    props = {key: value for key, value in node.items() if key not in _RELEASE_NODE_KEYS and value != []}
    props["name"] = node.get("name") or node.get("name_vi") or node.get("label_vi") or node.get("name_en") or node["kind"]
    return props


def merge_edge_properties(existing: dict | None, properties: dict, evidence: list[dict]) -> dict:
    """Cạnh đã có giữ nguyên chứng cứ cũ, chỉ nối thêm đoạn trích mới (bỏ trùng theo sách, trang, đoạn trích)."""
    old = existing or {}
    if old.get("polarity") and properties.get("polarity") and old["polarity"] != properties["polarity"]:
        raise ValueError(f"Cạnh đã có trong graph với polarity khác: {old['polarity']} ≠ {properties['polarity']}")
    pairs = list(zip(old.get("sach", []), old.get("trang_goc", []), old.get("doan_trich", []), strict=True))
    for item in evidence:
        pair = (item["title"], item["original_page"], item["quote"])
        if pair not in pairs:
            pairs.append(pair)
    merged = {**old, **properties}
    # graph business lưu chứng cứ thành ba mảng song song
    merged["sach"] = [title for title, _, _ in pairs]
    merged["trang_goc"] = [page for _, page, _ in pairs]
    merged["doan_trich"] = [quote for _, _, quote in pairs]
    return merged


def publish_release(neo: Neo4jClient, release: dict) -> dict[str, int]:
    """Ghi release đã duyệt vào graph business: chỉ MERGE theo id, cạnh theo (nguồn, quan hệ, đích), không xoá gì."""
    kinds = {row["kind"] for row in release["nodes"]}
    if kinds - CORE_TYPES or {row["relation"] for row in release["edges"]} - CORE_RELATIONS.keys():
        raise ValueError("Node hoặc cạnh ngoài schema core")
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
    count = 0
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
            merged[key] = merge_edge_properties(merged.get(key, existing.get(key)), edge["properties"], edge_evidence)
        rows = [{"source": source, "target": target, "properties": properties} for (source, target), properties in merged.items()]
        statements.append((cast(LiteralString,
            f"UNWIND $rows AS row MATCH (a:{left} {{id: row.source}}), (b:{right} {{id: row.target}}) "
            f"MERGE (a)-[r:{relation}]->(b) SET r = row.properties"
        ), {"rows": rows}))
        count += len(rows)
    neo.write_sync(statements)
    return {"nodes": len(release["nodes"]), "edges": count}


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
