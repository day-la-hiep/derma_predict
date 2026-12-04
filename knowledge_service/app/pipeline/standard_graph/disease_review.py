import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from app.pipeline.document_ingest.textutil import sha
from app.pipeline.standard_graph.extract import canonical
from app.pipeline.standard_graph.prompt import REVIEW_PROMPT
from app.pipeline.standard_graph.schema import SCHEMA_VERSION

logger = logging.getLogger(__name__)


def get_presentation(item: dict) -> dict | None:
    """Presentation của mục biểu hiện đơn (có mặt); mục tiến triển, phủ định hay Contrast giữ nguyên mẫu riêng."""
    presentations = [node for node in item["nodes"] if node["kind"] == "Presentation"]
    if len(presentations) != 1:
        return None
    presentation = presentations[0]
    for edge in item["edges"]:
        if edge["relation"] == "HAS_PRESENTATION" and edge["target"] == presentation["id"]:
            if edge["properties"].get("polarity", "present") == "present":
                return presentation
    return None


def build_review_payload(disease: dict, items: list[dict]) -> dict:
    evidence = []
    for number, item in enumerate(items, 1):
        presentation = get_presentation(item)
        assert presentation is not None
        evidence.append({"id": f"E{number}", "section": item["source"].get("section_title", ""), "quote": item["quote"],
                         "parts": presentation.get("label_vi", "")})
    return {"disease": disease["name_vi"], "evidence": evidence}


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


def read_review_reply(reply: Any, count: int) -> tuple[dict[int, str], dict[int, tuple[str, str]]]:
    """Trả lời của LLM → (vị trí mục bị loại → lý do, vị trí mục → (thể, giai đoạn)); mục bị bỏ sót giữ nguyên."""
    refs = {f"E{number}": number - 1 for number in range(1, count + 1)}
    rejected: dict[int, str] = {}
    groups: dict[int, tuple[str, str]] = {}
    reply = reply if isinstance(reply, dict) else {}
    for row in reply.get("rejected") or []:
        if not isinstance(row, dict):
            continue
        for ref in get_refs(row.get("evidence")):
            if ref in refs:
                rejected.setdefault(refs[ref], str(row.get("reason") or ""))
    for row in reply.get("groups") or []:
        if not isinstance(row, dict):
            continue
        key = (" ".join(str(row.get("variant") or "").split()), " ".join(str(row.get("stage") or "").split()))
        for ref in get_refs(row.get("evidence")):
            if ref in refs and refs[ref] not in rejected:
                groups.setdefault(refs[ref], key)
    return rejected, groups


def describe_group(variant: str, stage: str) -> str:
    return " · ".join(part for part in (variant, stage) if part) or "đặc điểm chung"


def regroup_item(item: dict, variant: str, stage: str) -> dict:
    """Đổi Presentation của một mục sang mẫu chung của nhóm (bệnh, thể, giai đoạn); cạnh thành phần giữ câu trích của chính mục."""
    disease_id = item["source"]["disease_id"]
    presentation = get_presentation(item)
    assert presentation is not None
    old_id = presentation["id"]
    label = describe_group(variant, stage)
    new_id = "pattern:" + sha(SCHEMA_VERSION, "PresentationGroup", disease_id, variant, stage)
    nodes = [node for node in item["nodes"] if node["id"] != old_id]
    nodes.append({"id": new_id, "kind": "Presentation", "label_vi": label})
    edges = []
    for edge in item["edges"]:
        source = new_id if edge["source"] == old_id else edge["source"]
        target = new_id if edge["target"] == old_id else edge["target"]
        # thuộc tính riêng của một câu (freq, characteristic) không còn đúng cho cả nhóm
        properties = {"polarity": "present"} if edge["relation"] == "HAS_PRESENTATION" else edge["properties"]
        edges.append({**edge, "source": source, "target": target, "properties": properties})
    if variant or stage:
        context_id = "pattern:" + sha(SCHEMA_VERSION, "Context", variant, stage)
        context = {"id": context_id, "kind": "Context", "label_vi": label}
        if variant:
            context["variant"] = variant
        if stage:
            context["stage"] = stage
        nodes.append(context)
        edges.append({"source": new_id, "relation": "IN_CONTEXT", "target": context_id, "properties": {}})
    return {**item, "nodes": sorted(nodes, key=lambda node: node["id"]), "edges": sorted(edges, key=canonical)}


async def review_by_disease(
    candidates: list[dict], diseases: dict[str, dict], call_llm_json: Callable[[str, str], Awaitable[Any]], concurrency: int,
) -> list[dict]:
    """Candidate hợp lệ của cả sách → theo từng bệnh: LLM loại mục sai (kèm lý do) và gom mục biểu hiện theo thể / giai đoạn."""
    items_by_disease: dict[str, list[dict]] = defaultdict(list)
    # Chỉ mục biểu hiện qua LLM: đưa cả mục tiến triển / toàn thân thì model loại chúng vì "không gom được"
    reviewed: list[dict] = [item for item in candidates if not get_presentation(item)]
    for item in candidates:
        if get_presentation(item):
            items_by_disease[item["source"]["disease_id"]].append(item)
    gate = asyncio.Semaphore(concurrency)

    async def review_disease(disease_id: str, items: list[dict]) -> None:
        async with gate:
            try:
                reply = await call_llm_json(REVIEW_PROMPT, canonical(build_review_payload(diseases[disease_id], items)))
            except Exception as exc:  # noqa: BLE001  # một bệnh lỗi không làm hỏng cả sách; mục của bệnh đó giữ như lúc trích
                logger.warning("Không đánh giá lại được %s (%d mục), giữ nguyên: %s", disease_id, len(items), exc)
                reviewed.extend(items)
                return
        rejected, groups = read_review_reply(reply, len(items))
        missing = [index for index in range(len(items)) if index not in rejected and index not in groups]
        if missing:
            logger.warning("%s: LLM bỏ sót %d mục biểu hiện khi gom, giữ mẫu riêng", disease_id, len(missing))
        for index, item in enumerate(items):
            if index in rejected:
                reviewed.append({**item, "decision": "rejected", "review": {"reason": rejected[index]}})
            elif index in groups:
                reviewed.append(regroup_item(item, *groups[index]))
            else:
                reviewed.append(item)

    async with asyncio.TaskGroup() as tasks:
        for disease_id, items in items_by_disease.items():
            tasks.create_task(review_disease(disease_id, items))
    return reviewed
