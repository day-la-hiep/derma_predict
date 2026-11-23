"""Phát hành snapshot đã duyệt và đọc graph chuẩn theo phạm vi."""
from collections import defaultdict
from typing import LiteralString, cast

from derma_shared.disease_concepts import get_concept_table, normalize_name

from app.infra.neo4j_client import Neo4jClient
from app.pipeline.document_ingest.textutil import sha
from app.pipeline.standard_kb.derive import validate_acyclic
from app.pipeline.standard_kb.extract import canonical
from app.pipeline.standard_kb.schema import CORE_RELATIONS, CORE_TYPES, PATTERNS, SCHEMA_VERSION, Review


def candidate_id(candidate: dict) -> str:
    return sha(canonical({k: v for k, v in candidate.items() if k != "id"}))


def snapshot_id(snapshot: dict) -> str:
    return sha(canonical({k: v for k, v in snapshot.items() if k != "snapshot"}))


def _reviewed_candidates(snapshot: dict, review: Review) -> list[tuple[dict, str]]:
    if snapshot.get("schema_version") != SCHEMA_VERSION or snapshot_id(snapshot) != review.snapshot or snapshot.get("snapshot") != review.snapshot:
        raise ValueError("Review không khớp snapshot hoặc phiên bản schema")
    candidates = {item["id"]: item for item in snapshot["candidates"]}
    if len(candidates) != len(snapshot["candidates"]) or any(
        key != candidate_id(item) for key, item in candidates.items()
    ):
        raise ValueError("Candidate có ID trùng hoặc nội dung đã đổi")
    if any(dec.candidate_id not in candidates for dec in review.decisions):
        raise ValueError("Review tham chiếu candidate không tồn tại")
    return [(candidates[dec.candidate_id], dec.reviewer) for dec in review.decisions if dec.decision == "approved"]


def build_release(inputs: list[tuple[dict, Review]]) -> dict:
    if not inputs:
        raise ValueError("Cần ít nhất một snapshot để tạo release")
    baseline = inputs[0][0]
    accepted: dict[str, tuple[dict, str]] = {}
    snapshots: set[str] = set()
    for snapshot, review in inputs:
        if any(snapshot[k] != baseline[k] for k in ("scope", "vocabulary")):
            raise ValueError("Các snapshot phải dùng cùng scope và vocabulary")
        if snapshot.get("normalization") != baseline.get("normalization"):
            raise ValueError("Các snapshot phải dùng cùng quyết định chuẩn hoá")
        if review.snapshot in snapshots:
            raise ValueError("Snapshot bị lặp trong một release")
        snapshots.add(review.snapshot)
        for item, reviewer in _reviewed_candidates(snapshot, review):
            if item["id"] in accepted:
                raise ValueError("Candidate xuất hiện ở nhiều snapshot")
            accepted[item["id"]] = (item, reviewer)
    if not accepted:
        raise ValueError("Release chưa có dữ kiện được duyệt")

    nodes: dict[str, dict] = {}
    edges: dict[str, dict] = {}
    evidence = []
    polarities: dict[tuple[str, str, str], set] = defaultdict(set)
    for item, reviewer in accepted.values():
        if item["status"] != "candidate":
            raise ValueError(f"Candidate chưa map xong: {item['id']}")
        if blocker := item["source"].get("release_blocker"):
            raise ValueError(f"Candidate {item['id']} chưa phát hành được: {blocker}")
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
            src, dst = edge["source"], edge["target"]
            if not endpoints or nodes[src]["kind"] not in endpoints[0] or nodes[dst]["kind"] not in endpoints[1]:
                raise ValueError("Cạnh ngoài schema core")
            key = (src, edge["relation"], dst)
            if (polarity := edge["properties"].get("polarity")) is not None:
                polarities[key].add(polarity)
                if len(polarities[key]) > 1:
                    raise ValueError(f"Giải quyết claim trái polarity trước khi nạp: {key}")
            ident = sha(canonical(edge))
            edges.setdefault(ident, {**edge, "id": ident, "evidence_ids": []})["evidence_ids"].append(item["id"])

    release_id = sha(*sorted(snapshots), canonical(sorted((ident, reviewer) for ident, (_, reviewer) in accepted.items())))
    validate_acyclic(edges.values())
    return {
        "id": release_id, "snapshots": sorted(snapshots), "schema_version": SCHEMA_VERSION,
        "scope_version": baseline["scope_version"], "vocabulary_version": baseline["vocabulary_version"],
        "normalization_status": "approved" if baseline.get("normalization") else "pilot",
        "nodes": list(nodes.values()), "edges": list(edges.values()), "evidence": evidence,
    }


def publish_release(neo: Neo4jClient, release: dict) -> None:
    release_id = release["id"]
    neo.run_sync("CREATE CONSTRAINT kb_release_id IF NOT EXISTS FOR (n:KBRelease) REQUIRE n.id IS UNIQUE")
    neo.run_sync("CREATE CONSTRAINT kb_concept_release_id IF NOT EXISTS FOR (n:KBConcept) REQUIRE (n.release_id, n.id) IS UNIQUE")
    neo.run_sync("CREATE CONSTRAINT kb_evidence_release_id IF NOT EXISTS FOR (n:KBEvidence) REQUIRE (n.release_id, n.candidate_id) IS UNIQUE")
    # Khóa release trong transaction để serialize hai lần publish cùng snapshot.
    statements: list[tuple[LiteralString, dict]] = [
        (
            "MERGE (r:KBRelease {id: $release_id}) SET r += $meta, r.status = 'approved'",
            {"release_id": release_id, "meta": {
                k: release[k] for k in ("snapshots", "schema_version", "scope_version", "vocabulary_version", "normalization_status")
            }},
        ),
        (
            "UNWIND $rows AS row "
            "MERGE (e:KBEvidence {release_id: $release_id, candidate_id: row.candidate_id}) SET e += row",
            {"release_id": release_id, "rows": release["evidence"]},
        ),
    ]
    for kind in sorted({row["kind"] for row in release["nodes"]}):
        if kind not in CORE_TYPES:
            raise ValueError("Loại node ngoài schema core")
        labels = f"KBConcept:{kind}" + (":KBPattern" if kind in PATTERNS else "")
        statements.append((cast(LiteralString,
            f"UNWIND $rows AS row "
            f"MERGE (n:KBConcept {{release_id: $release_id, id: row.id}}) "
            f"SET n:{labels}, n += row, n.status = 'approved', "
            f"n.name = coalesce(row.name, row.label_vi, row.name_vi, row.name_en, row.kind) "
            f"FOREACH (_ IN CASE WHEN row.criteria_kind = 'red_flag' THEN [1] ELSE [] END | SET n:KBRedFlag)"
        ), {"release_id": release_id, "rows": [row for row in release["nodes"] if row["kind"] == kind]}))
    for relation in sorted({row["relation"] for row in release["edges"]}):
        if relation not in CORE_RELATIONS:
            raise ValueError("Loại cạnh ngoài schema core")
        statements.append((cast(LiteralString,
            f"UNWIND $rows AS row "
            f"MATCH (a:KBConcept {{release_id: $release_id, id: row.source}}), "
            f"(b:KBConcept {{release_id: $release_id, id: row.target}}) "
            f"MERGE (a)-[r:{relation} {{id: row.id}}]->(b) "
            f"SET r += row.properties, r.status = 'approved', r.layer = 'standard', "
            f"r.derived = false, r.evidence_ids = row.evidence_ids"
        ), {"release_id": release_id, "rows": [row for row in release["edges"] if row["relation"] == relation]}))
    neo.write_sync(statements)


def disease_profile(neo: Neo4jClient, release_id: str, disease_id: str) -> dict:
    evidence = neo.run_sync(
        "MATCH (:KBRelease {id: $release_id, status: 'approved'}) "
        "MATCH (e:KBEvidence {release_id: $release_id, status: 'approved'}) "
        "WHERE e.disease_id = $disease_id "
        "RETURN properties(e) AS evidence ORDER BY e.document_id, e.original_page, e.candidate_id",
        release_id=release_id, disease_id=disease_id,
    )
    edges = neo.run_sync(
        "MATCH (a:KBConcept {release_id: $release_id})-[r]->(b:KBConcept {release_id: $release_id}) "
        "WHERE r.status = 'approved' AND any(id IN r.evidence_ids WHERE id IN $ids) "
        "RETURN properties(a) AS source, type(r) AS relation, properties(b) AS target, properties(r) AS properties "
        "ORDER BY a.id, relation, b.id",
        release_id=release_id, ids=[row["evidence"]["candidate_id"] for row in evidence],
    ) if evidence else []
    return {"disease_id": disease_id, "edges": edges, "evidence": [row["evidence"] for row in evidence]}


async def resolve_patient_facts(neo: Neo4jClient, release_id: str, facts: list[dict]) -> list[dict]:
    """Gắn ID lúc đọc để giữ nguyên lịch sử, phủ định và phạm vi hồ sơ."""
    nodes = await neo.run(
        "MATCH (:KBRelease {id: $release_id, status: 'approved'}) "
        "MATCH (n:KBConcept {release_id: $release_id, status: 'approved'}) "
        "WHERE NOT n:KBPattern RETURN n.id AS id, n.kind AS kind, n.name_vi AS name_vi, "
        "n.name_en AS name_en, coalesce(n.synonyms, []) AS synonyms",
        release_id=release_id,
    )
    by_name: dict[tuple[str, str], set[str]] = defaultdict(set)
    by_id = {n["id"] for n in nodes}
    for n in nodes:
        for name in (n["name_vi"], n["name_en"], *n["synonyms"]):
            if name:
                by_name[n["kind"], normalize_name(name)].add(n["id"])
    kinds = {
        "disease": {"KBDisease"},
        "drug": {"KBDrug"},
        "exposure": {"KBExposure", "KBAllergen"},
        "effect/phenotype": {"KBSymptom", "KBClinicalSign", "KBSystemicFinding", "KBLesion"},
        "body_site": {"KBBodySite"},
        "lesion": {"KBLesion"},
        "dermo": {"KBDisease", "KBLesion", "KBClinicalSign"},
    }
    table = get_concept_table()
    output = []
    for fact in facts:
        object_type = fact.get("object_type")
        allowed = kinds.get(object_type, set()) if isinstance(object_type, str) else set()
        raw_id = fact.get("kg_node_id")
        disease_id = "disease:" + table.resolve(raw_id).removeprefix("disease:") if raw_id and object_type == "disease" else None
        if disease_id in by_id:
            matches = {disease_id}
        else:
            matches = set().union(*(
                by_name.get((kind, normalize_name(text)), set())
                for kind in allowed for text in (fact.get("label"), fact.get("kg_name")) if text
            ))
        output.append({**fact, "kb_version": release_id, "kb_concept_id": next(iter(matches)) if len(matches) == 1 else None,
                       "link_status": "linked" if len(matches) == 1 else ("ambiguous" if matches else "unmatched")})
    return output
