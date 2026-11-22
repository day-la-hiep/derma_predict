import logging
from collections import Counter
from typing import Any

from derma_shared.disease_concepts import PREFIX, get_concept_table
from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.deps import get_knowledge_client
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.diagnosis import EvidenceRow, Hypothesis
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.tools.v3.propose_more import resolve_names
from app.tools.v3.reason_cot import Reasoning, get_fact_code
from app.tools.v3.verify_claims import get_support_chunks

logger = logging.getLogger(__name__)

MAX_REVISIONS = 2
MAX_ADD = 3
MAX_BOOK_CANDIDATES = 5
# nhóm ung thư da của bảng bệnh chuẩn: bệnh con không được revise bỏ (an toàn)
SKIN_CANCER_GROUP = "2898"


def is_malignant(disease_id: str) -> bool:
    table = get_concept_table()
    raw = table.resolve(disease_id).removeprefix(PREFIX)
    return raw == SKIN_CANCER_GROUP or SKIN_CANCER_GROUP in table.get_ancestors(raw)


async def get_book_candidates(state: PreDiagnosisState, hypotheses: list[Hypothesis]) -> list[dict[str, str]]:
    """Bệnh được nhắc trong các đoạn sách đã tìm mà chưa là giả thuyết, nhiều đoạn nhắc trước; chỉ giữ bệnh da liễu có tên."""
    table = get_concept_table()
    skip = {h.disease_id for h in hypotheses} | set(state.get("dropped", []))
    counts: Counter[str] = Counter()
    for chunks in state.get("chunks", {}).values():
        for chunk in chunks:
            counts.update({table.resolve(i) for i in chunk.get("mentioned_disease_ids", [])})
    counts.update(table.resolve(i) for i in state.get("outside_mentions", []))
    ranked = [d for d, _ in counts.most_common() if d not in skip and not table.is_group(d)][:MAX_BOOK_CANDIDATES * 2]
    if not ranked:
        return []
    try:
        info = await get_knowledge_client().get_disease_info([d.removeprefix(PREFIX) for d in ranked])
    except Exception as exc:  # noqa: BLE001  # không có tên thì không gợi ý, reflect vẫn chạy
        logger.warning("revise: không lấy được thông tin bệnh gợi ý từ sách: %s", exc)
        return []
    out = [{"disease_id": d, "name": info[raw]["name"]} for d in ranked if (raw := d.removeprefix(PREFIX)) in info and info[raw].get("derma")]
    return out[:MAX_BOOK_CANDIDATES]


def can_drop(row: EvidenceRow | None) -> bool:
    """Chỉ bỏ bệnh có bằng chứng phản bác, hoặc không có gì ủng hộ (cả KG lẫn sách)."""
    if row is None:
        return True
    return bool(row.contradicted) or any(n.stance == "refute" for n in row.guideline) or (not row.matched and not get_support_chunks(row))


def get_revision_plan(reasoning: Reasoning, facts: list[Fact], hypotheses: list[Hypothesis], rows: list[EvidenceRow]) -> dict[str, Any]:
    """Giữ phần sửa có căn cứ: bệnh thêm phải giải thích ≥1 dữ kiện CÓ; bệnh bỏ phải có phản bác và không phải ung thư."""
    present = {get_fact_code(i) for i, f in enumerate(facts) if f.assertion == "present"}
    current = {h.name.strip().lower() for h in hypotheses}
    adds = [a.model_dump() for a in reasoning.revise_add[:MAX_ADD]
            if a.name.strip() and a.name.strip().lower() not in current and present.intersection(a.facts)]
    by_id = {r.disease_id: r for r in rows}
    ids = {h.disease_id for h in hypotheses}
    drops = [d for d in dict.fromkeys(reasoning.revise_drop) if d in ids and not is_malignant(d) and can_drop(by_id.get(d))]
    if len(adds) < len(reasoning.revise_add) or len(drops) < len(reasoning.revise_drop):
        logger.info("revise: bỏ phần sửa không đủ căn cứ (thêm %d/%d, bỏ %d/%d)", len(adds), len(reasoning.revise_add), len(drops), len(reasoning.revise_drop))
    return {"add": adds, "drop": drops}


async def revise(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    table = get_concept_table()
    hypotheses = [Hypothesis.model_validate(item) for item in state.get("hypotheses", [])]
    plan = state.get("revision_plan", {})
    dropped = [*state.get("dropped", []), *plan.get("drop", [])]
    kept = [h for h in hypotheses if h.disease_id not in set(dropped)]
    # tên trùng gợi ý từ sách thì lấy luôn id, còn lại tra bảng bệnh chuẩn / knowledge như propose_more
    known = {c["name"].strip().lower(): c["disease_id"] for c in state.get("book_candidates", [])}
    names = [a["name"].strip() for a in plan.get("add", [])]
    resolved = [{"disease_id": known[n.lower()], "name": n} for n in names if n.lower() in known]
    resolved += await resolve_names([n for n in names if n.lower() not in known])
    present = {h.disease_id for h in kept}
    added: list[Hypothesis] = []
    for item in resolved:
        disease_id = table.resolve(item["disease_id"])
        if disease_id in present or disease_id in dropped or table.is_group(disease_id):
            continue
        present.add(disease_id)
        added.append(Hypothesis(disease_id=disease_id, name=item["name"], score=0.0, signals={"revised": 1.0}))
    revisions = state.get("revisions", 0) + 1
    await emit_tool_step(runtime.context, "revise", {"add": [h.name for h in added], "drop": plan.get("drop", [])},
                         f"vòng sửa {revisions}: thêm {', '.join(h.name for h in added) or 'không'}; bỏ {len(plan.get('drop', []))} bệnh")
    # bệnh thêm lưu vào proposed để lượt sau (hypothesize tính lại) không mất
    proposed = [*state.get("proposed", []), *({"disease_id": h.disease_id, "name": h.name, "score": 0.0} for h in added)]
    return {"hypotheses": [h.model_dump() for h in [*kept, *added]], "dropped": dropped, "revisions": revisions, "proposed": proposed}
