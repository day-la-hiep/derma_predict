import logging
from collections import defaultdict
from typing import Any

from app.pipeline.standard_graph.schema import CORE_RELATIONS, CORE_TYPES

logger = logging.getLogger(__name__)
EVIDENCE_FIELDS = ("document_id", "title", "chunk_id", "section_title", "original_page")


LIST_EDGE_FIELDS = ("freq", "phac_do", "recommend", "when", "purpose", "feature")
REGIMEN_FIELDS = ("line", "route", "dose", "frequency", "duration", "note")


def merge_texts(*values: Any) -> list[str]:
    """Gộp tần suất / phác đồ của cùng một cạnh từ nhiều câu / sách thành danh sách không trùng; cạnh cũ lưu chuỗi đơn vẫn đọc được."""
    merged: list[str] = []
    for value in values:
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, str) and item and item not in merged:
                merged.append(item)
    return merged


def collapse_treatments(assertion: dict) -> tuple[list[dict], list[dict]]:
    """Phác đồ một thuốc thành cạnh thuốc —TREATS→ bệnh mang phác đồ; phối hợp thuốc / phương pháp không dùng thuốc giữ node Treatment."""
    nodes = {node["id"]: node for node in assertion["nodes"]}
    outgoing: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for edge in assertion["edges"]:
        outgoing[edge["source"]][edge["relation"]].append(edge)
    replaced: dict[str, dict] = {}
    for ident, node in nodes.items():
        relations = outgoing[ident]
        if node["kind"] != "Treatment" or node.get("method") or sorted(relations) != ["TREATS", "USES"]:
            continue
        if len(relations["TREATS"]) != 1 or len(relations["USES"]) != 1:
            continue
        treats, uses = relations["TREATS"][0], relations["USES"][0]
        regimen = " · ".join(str(node[field]) for field in REGIMEN_FIELDS if node.get(field))
        properties = {**treats["properties"], **({"phac_do": [regimen]} if regimen else {})}
        replaced[ident] = {"source": uses["target"], "relation": "TREATS", "target": treats["target"], "properties": properties}
    if not replaced:
        return assertion["nodes"], assertion["edges"]
    edges = [edge for edge in assertion["edges"] if edge["source"] not in replaced] + list(replaced.values())
    return [node for ident, node in nodes.items() if ident not in replaced], edges


def to_evidence(candidate: dict) -> dict:
    return {"candidate_id": candidate["id"], **{key: candidate["source"][key] for key in EVIDENCE_FIELDS},
            "quote": candidate["quote"], "more_quotes": candidate.get("more_quotes", [])}


def get_cited_text(evidence: dict) -> str:
    """Đoạn trích chính và các đoạn trích thêm theo thứ tự đọc; " … " vì các đoạn không liền nhau trong sách."""
    more = evidence.get("more_quotes") or []
    page = evidence.get("original_page")

    def cite(row: dict) -> str:
        # trang_goc trên cạnh chỉ là trang của trích chính; đoạn thêm ở trang khác ghi trang ngay trong đoạn trích
        other = row.get("original_page")
        return f"[tr.{other}] {row['quote']}" if other is not None and other != page else row["quote"]

    parts = [cite(row) for row in more if row["before"]] + [evidence["quote"]] + [cite(row) for row in more if not row["before"]]
    return " … ".join(parts)


def build_assertions(candidates: list[dict]) -> dict[str, dict]:
    """Mỗi candidate (một câu trích) là một assertion; cạnh trùng giữa các câu được gộp lúc dựng release."""
    assertions: dict[str, dict] = {}
    for candidate in candidates:
        assertions[candidate["id"]] = {"key": candidate["id"], "disease_id": candidate["source"]["disease_id"], "nodes": candidate["nodes"],
                                       "edges": candidate["edges"], "evidence": [to_evidence(candidate)], "status": "accepted"}
    return assertions


def build_release(graph: dict) -> dict:
    """Assertion đã duyệt → node, cạnh và câu trích để nạp graph."""
    nodes: dict[str, dict] = {}
    edges: dict[tuple[str, str, str], dict] = {}
    evidence: dict[str, dict] = {}
    for assertion in graph["assertions"].values():
        candidate_ids = [row["candidate_id"] for row in assertion["evidence"]]
        for row in assertion["evidence"]:
            evidence.setdefault(row["candidate_id"], row)
        assertion_nodes, assertion_edges = collapse_treatments(assertion)
        for node in assertion_nodes:
            nodes[node["id"]] = node
        conflicting = False
        for edge in assertion_edges:
            row = edges.get((edge["source"], edge["relation"], edge["target"]))
            if row and row["properties"].get("polarity", "present") != edge["properties"].get("polarity", "present"):
                conflicting = True
        if conflicting:
            # cùng cạnh khác polarity (có / không có): giữ bản nạp trước, chờ người duyệt
            logger.warning("Assertion %s trái polarity với cạnh đã có, chưa nạp", assertion["key"])
            continue
        for edge in assertion_edges:
            key = (edge["source"], edge["relation"], edge["target"])
            row = edges.setdefault(key, {**edge, "properties": {**edge["properties"], "status": assertion["status"]}, "evidence_ids": []})
            # nhiều câu nêu tần suất ("hay gặp", "50%") / phác đồ khác nhau cho cùng cạnh: giữ tất cả, không lấy câu đầu
            for field in LIST_EDGE_FIELDS:
                values = merge_texts(row["properties"].get(field), edge["properties"].get(field))
                if values:
                    row["properties"][field] = values
            row["evidence_ids"] += [ident for ident in candidate_ids if ident not in row["evidence_ids"]]
    for node in nodes.values():
        if node["kind"] not in CORE_TYPES:
            raise ValueError(f"Loại node ngoài schema core: {node['kind']}")
    for edge in edges.values():
        endpoints = CORE_RELATIONS.get(edge["relation"])
        if not endpoints or nodes[edge["source"]]["kind"] not in endpoints[0] or nodes[edge["target"]]["kind"] not in endpoints[1]:
            raise ValueError(f"Cạnh ngoài schema core: {edge['relation']}")
    return {"nodes": list(nodes.values()), "edges": list(edges.values()), "evidence": list(evidence.values())}
