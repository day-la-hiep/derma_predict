import asyncio
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from app.pipeline.document_ingest.textutil import sha
from app.pipeline.standard_graph.extract import canonical
from app.pipeline.standard_graph.prompt import PHASE2_PROMPT
from app.pipeline.standard_graph.schema import CORE_RELATIONS, CORE_TYPES

logger = logging.getLogger(__name__)
EVIDENCE_FIELDS = ("document_id", "title", "chunk_id", "section_title", "original_page")


def get_presentation(item: dict) -> dict | None:
    """Presentation của mục biểu hiện đơn (có mặt); mục tiến triển, phủ định hay Contrast không tính."""
    presentations = [node for node in item["nodes"] if node["kind"] == "Presentation"]
    if len(presentations) != 1:
        return None
    presentation = presentations[0]
    for edge in item["edges"]:
        if edge["relation"] == "HAS_PRESENTATION" and edge["target"] == presentation["id"]:
            if edge["properties"].get("polarity", "present") == "present":
                return presentation
    return None


def get_refs(value: Any) -> list[str]:
    # LLM có lúc trả {"id": "E1"} hoặc một danh sách thay vì chuỗi "E1"
    values = value if isinstance(value, list) else [value]
    refs: list[str] = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("id") or item.get("evidence")
        if isinstance(item, str):
            refs.append(item)
    return refs


def get_assertion_key(candidate: dict) -> str:
    # pattern ID đã băm theo các thành phần chuẩn hoá nên cạnh trùng ⇔ cùng dữ kiện, cùng polarity, cùng qualifier
    return sha(candidate["source"]["disease_id"], canonical(sorted(candidate["edges"], key=canonical)))


def get_evidence_key(evidence: dict) -> tuple:
    return evidence["document_id"], evidence["chunk_id"], evidence["quote"]


def to_evidence(candidate: dict) -> dict:
    return {"candidate_id": candidate["id"], **{key: candidate["source"][key] for key in EVIDENCE_FIELDS}, "quote": candidate["quote"]}


def add_evidence(target: dict, evidence: list[dict]) -> None:
    known = {get_evidence_key(row) for row in target["evidence"]}
    target["evidence"] += [row for row in evidence if get_evidence_key(row) not in known]


def group_candidates(candidates: list[dict], graph: dict) -> dict[str, dict]:
    """Dedup tất định: candidate cùng dữ kiện thành một assertion; trùng assertion đã có thì chỉ gộp câu trích."""
    new: dict[str, dict] = {}
    for candidate in candidates:
        key = get_assertion_key(candidate)
        if key in graph["rejected"]:
            continue
        criteria = [candidate["criterion"]] if candidate.get("criterion") else []
        target = graph["assertions"].get(key) or new.get(key)
        if target is None:
            new[key] = {"key": key, "disease_id": candidate["source"]["disease_id"], "nodes": candidate["nodes"],
                        "edges": candidate["edges"], "evidence": [to_evidence(candidate)], "label": "complement",
                        "contexts": [], "status": "accepted", "criteria": criteria}
            continue
        target.setdefault("criteria", []).extend(row for row in criteria if row not in target["criteria"])
        add_evidence(target, [to_evidence(candidate)])
    return new


def describe_assertion(assertion: dict) -> dict:
    first = assertion["evidence"][0]
    names = {node["id"]: node.get("name_vi") or node.get("label_vi") or node["id"] for node in assertion["nodes"]}
    # ghi rõ phủ định để Phase 2 không đọc "không đau" thành "đau"
    facts = []
    for edge in assertion["edges"]:
        if edge["target"].startswith("pattern:"):
            continue
        fact = f"{edge['relation']}: {names[edge['target']]}"
        if edge["properties"].get("lesion"):
            fact += f" (của {edge['properties']['lesion']})"
        if edge["properties"].get("polarity") == "absent":
            fact += " (KHÔNG có)"
        facts.append(fact)
    if any(e["relation"] == "HAS_PRESENTATION" and e["properties"].get("polarity") == "absent" for e in assertion["edges"]):
        facts.append("cả biểu hiện: KHÔNG có ở bệnh này")
    if get_presentation(assertion):
        kind = "biểu hiện"
    elif any(edge["relation"] == "HAS_SITE" for edge in assertion["edges"]):
        kind = "vị trí"
    else:
        kind = "quan hệ khác"
    return {"kind": kind, "section": first["section_title"], "quote": first["quote"], "facts": facts}


def read_review_reply(reply: Any, items: list[dict], existing: list[dict]) -> None:
    refs = {f"E{number}": item for number, item in enumerate(items, 1)}
    known = {f"K{number}": item for number, item in enumerate(existing, 1)}
    reply = reply if isinstance(reply, dict) else {}
    for row in reply.get("rejected") or []:
        for ref in get_refs((row or {}).get("evidence")):
            if ref in refs:
                refs[ref]["status"] = "rejected"
                refs[ref]["reason"] = str(row.get("reason") or "")
    for row in reply.get("relations") or []:
        for ref in get_refs((row or {}).get("evidence")):
            if ref in refs and refs[ref]["status"] != "rejected":
                refs[ref]["label"] = row.get("label") or "complement"
                refs[ref]["of"] = known.get(row.get("of") or "", {}).get("key", "")
    for row in reply.get("contexts") or []:
        context = {"variant": " ".join(str(row.get("variant") or "").split()), "stage": " ".join(str(row.get("stage") or "").split())}
        if not (context["variant"] or context["stage"]):
            continue
        for ref in get_refs((row or {}).get("evidence")):
            if ref in refs and context not in refs[ref]["contexts"]:
                refs[ref]["contexts"].append(context)


async def review_assertions(
    new: dict[str, dict], graph: dict, diseases: dict[str, dict],
    call_llm_json: Callable[[str, str], Awaitable[Any]], concurrency: int,
) -> None:
    """Phase 2 theo từng bệnh: loại mục sai, so với dữ kiện đã có (equivalent / complement / conflict), gắn thể / giai đoạn."""
    by_disease: dict[str, list[dict]] = defaultdict(list)
    for assertion in new.values():
        by_disease[assertion["disease_id"]].append(assertion)
    gate = asyncio.Semaphore(concurrency)

    async def review(disease_id: str, items: list[dict]) -> None:
        existing = [row for row in graph["assertions"].values() if row["disease_id"] == disease_id]
        payload = {"disease": diseases[disease_id]["name_vi"],
                   "existing": [{"id": f"K{number}", **describe_assertion(row)} for number, row in enumerate(existing, 1)],
                   "new": [{"id": f"E{number}", **describe_assertion(row)} for number, row in enumerate(items, 1)]}
        async with gate:
            try:
                reply = await call_llm_json(PHASE2_PROMPT, canonical(payload))
            except Exception as exc:  # noqa: BLE001  # một bệnh lỗi không chặn cả sách; mục mới giữ là complement
                logger.warning("Phase 2 %s (%d mục) lỗi LLM, giữ mục mới là complement: %s", disease_id, len(items), exc)
                return
        read_review_reply(reply, items, existing)

    async with asyncio.TaskGroup() as tasks:
        for disease_id, items in by_disease.items():
            tasks.create_task(review(disease_id, items))


def merge_reviewed(new: dict[str, dict], graph: dict) -> Counter[str]:
    counts: Counter[str] = Counter()
    for key, assertion in new.items():
        if assertion["status"] == "rejected":
            graph["rejected"][key] = assertion
            counts["rejected"] += 1
        elif assertion["label"] == "equivalent" and assertion.get("of") in graph["assertions"]:
            target = graph["assertions"][assertion["of"]]
            add_evidence(target, assertion["evidence"])
            target.setdefault("criteria", []).extend(row for row in assertion["criteria"] if row not in target["criteria"])
            counts["equivalent"] += 1
        else:
            if assertion["label"] == "conflict":
                assertion["status"] = "conflict"
            graph["assertions"][key] = assertion
            counts[assertion["label"]] += 1
    return counts


def build_release(graph: dict) -> dict:
    """Assertion đã duyệt → node, cạnh (kèm thể / giai đoạn, bệnh của tiến triển) và câu trích để nạp graph."""
    nodes: dict[str, dict] = {}
    edges: dict[tuple[str, str, str], dict] = {}
    evidence: dict[str, dict] = {}
    for assertion in graph["assertions"].values():
        # Presentation / BodySite là node dùng chung giữa các bệnh: thể / giai đoạn ghi trên cạnh từ bệnh, không gắn vào node
        labels = [" · ".join(value for value in (row["variant"], row["stage"]) if value) for row in assertion["contexts"]]
        candidate_ids = [row["candidate_id"] for row in assertion["evidence"]]
        for row in assertion["evidence"]:
            evidence.setdefault(row["candidate_id"], row)
        for node in assertion["nodes"]:
            nodes[node["id"]] = node
        conflicting = False
        for edge in assertion["edges"]:
            row = edges.get((edge["source"], edge["relation"], edge["target"]))
            if row and row["properties"].get("polarity") != edge["properties"].get("polarity"):
                conflicting = True
        if conflicting:
            # cùng cạnh khác polarity (có / không có): giữ bản nạp trước, chờ người duyệt
            logger.warning("Assertion %s trái polarity với cạnh đã có, chưa nạp", assertion["key"])
            continue
        for edge in assertion["edges"]:
            key = (edge["source"], edge["relation"], edge["target"])
            row = edges.setdefault(key, {**edge, "properties": {**edge["properties"], "status": assertion["status"]}, "evidence_ids": []})
            if edge["relation"] in ("HAS_PRESENTATION", "HAS_SITE"):
                contexts = row["properties"].setdefault("ngu_canh", [])
                contexts += [label for label in labels if label not in contexts]
            if edge["relation"] == "EVOLVES_TO":
                # node Presentation dùng chung giữa các bệnh: ghi bệnh lên cạnh tiến triển để không rò sang bệnh khác
                diseases = row["properties"].setdefault("benh", [])
                if assertion["disease_id"] not in diseases:
                    diseases.append(assertion["disease_id"])
            row["evidence_ids"] += [ident for ident in candidate_ids if ident not in row["evidence_ids"]]
    add_criteria_sets(graph, nodes, edges)
    for node in nodes.values():
        if node["kind"] not in CORE_TYPES:
            raise ValueError(f"Loại node ngoài schema core: {node['kind']}")
    for edge in edges.values():
        endpoints = CORE_RELATIONS.get(edge["relation"])
        if not endpoints or nodes[edge["source"]]["kind"] not in endpoints[0] or nodes[edge["target"]]["kind"] not in endpoints[1]:
            raise ValueError(f"Cạnh ngoài schema core: {edge['relation']}")
    return {"nodes": list(nodes.values()), "edges": list(edges.values()), "evidence": list(evidence.values())}


def get_criterion_target(assertion: dict) -> str | None:
    """Node mà tiêu chí trỏ tới: biểu hiện / dấu hiệu / biểu hiện toàn thân của bệnh, hoặc phần diễn giải xét nghiệm."""
    for edge in assertion["edges"]:
        if edge["source"] == assertion["disease_id"] and edge["relation"] in ("HAS_PRESENTATION", "HAS_SYSTEMIC_FINDING", "HAS_CLINICAL_SIGN"):
            return edge["target"]
        if edge["relation"] == "INDICATES" and edge["target"] == assertion["disease_id"]:
            return edge["source"]
    return None


def add_criteria_sets(graph: dict, nodes: dict[str, dict], edges: dict[tuple[str, str, str], dict]) -> None:
    """Dựng CriteriaSet từ các mục mang `criterion`; tiêu chí trùng `item` là các lựa chọn HOẶC của cùng một tiêu chí."""
    members: dict[tuple[str, str], list[tuple[dict, dict]]] = defaultdict(list)
    for assertion in graph["assertions"].values():
        for criterion in assertion.get("criteria", []):
            members[(assertion["disease_id"], criterion["set"])].append((criterion, assertion))
    for (disease_id, name), rows in members.items():
        rule = rows[0][0]["rule"]
        set_id = f"pattern:{sha('CriteriaSet', disease_id, name)}"
        nodes[set_id] = {"id": set_id, "kind": "CriteriaSet", "name": name, "criteria_kind": rows[0][0]["kind"], "rule": rule, "label_vi": name}
        items = {criterion["item"] for criterion, _ in rows}
        threshold = re.search(r"min_of\((\d+)", rule)
        if threshold and int(threshold[1]) > len(items):
            logger.warning("Bộ tiêu chuẩn %s (%s) có %d tiêu chí, ít hơn ngưỡng %s: thiếu tiêu chí khi trích", name, disease_id, len(items), rule)
        applies = edges.setdefault((set_id, "APPLIES_TO", disease_id), {
            "source": set_id, "relation": "APPLIES_TO", "target": disease_id, "properties": {"status": "accepted"}, "evidence_ids": []})
        for criterion, assertion in rows:
            target = get_criterion_target(assertion)
            if target is None:
                logger.warning("Tiêu chí %s của %s không có node đích, bỏ: %s", criterion["item"], name, assertion["key"])
                continue
            row = edges.setdefault((set_id, "COUNTS_TOWARD", target), {
                "source": set_id, "relation": "COUNTS_TOWARD", "target": target,
                "properties": {"role": criterion["item"], "status": assertion["status"]}, "evidence_ids": []})
            candidate_ids = [evidence["candidate_id"] for evidence in assertion["evidence"]]
            for edge in (row, applies):
                edge["evidence_ids"] += [ident for ident in candidate_ids if ident not in edge["evidence_ids"]]
