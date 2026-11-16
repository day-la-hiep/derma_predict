import asyncio
import hashlib
import json
import logging
from typing import Any

from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.diagnosis import EvidenceLink, Hypothesis
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.tools.v3.annotate_guideline import annotate_guideline
from app.tools.v3.build_evidence_table import build_evidence_rows, build_kg_links, get_evidence_facts, render_evidence_row

logger = logging.getLogger(__name__)


async def _annotate(ctx: AgentContext, hyp: Hypothesis, facts: list[Fact], chunks: list[dict[str, Any]]) -> list[EvidenceLink] | None:
    try:
        return await annotate_guideline(ctx, hyp, facts, chunks)
    except Exception as exc:  # noqa: BLE001  # LLM lỗi: bệnh này chỉ còn bằng chứng đồ thị
        logger.warning("build_evidence: không đối chiếu được guideline cho %s: %s", hyp.disease_id, exc)
        return None


def annotation_key(hyp: Hypothesis, facts: list[Fact], chunks: list[dict[str, Any]]) -> str:
    payload = {"disease": hyp.model_dump(include={"disease_id", "name"}),
               "facts": [fact.model_dump(mode="json") for fact in facts], "chunks": chunks}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return f"v3:{hyp.disease_id}:{digest}"


async def build_evidence(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    facts = [Fact.model_validate(x) for x in state.get("facts", [])]
    hyps = [Hypothesis.model_validate(x) for x in state.get("hypotheses", [])]
    chunks = state.get("chunks", {})
    evidence_facts = get_evidence_facts(facts)

    annotated = set(state.get("annotated", []))
    old_links: dict[str, list[EvidenceLink]] = {}
    for item in state.get("evidence_links", []):
        link = EvidenceLink.model_validate(item)
        if link.source_type == "chunk":
            old_links.setdefault(link.disease_id, []).append(link)
    # mọi ứng viên đều được đối chiếu sách: cắt theo score thì điểm lại quyết định bệnh nào được đánh giá bằng tài liệu
    keys = {h.disease_id: annotation_key(h, evidence_facts, chunks.get(h.disease_id, [])) for h in hyps}
    cached = {h.disease_id for h in hyps if keys[h.disease_id] in annotated}
    pending = [h for h in hyps if h.disease_id not in cached]
    results = await asyncio.gather(*(_annotate(ctx, h, evidence_facts, chunks.get(h.disease_id, [])) for h in pending))
    chunk_links = [link for disease_id in cached for link in old_links.get(disease_id, [])]
    current_keys = {keys[disease_id] for disease_id in cached}
    for hyp, links in zip(pending, results, strict=True):
        if links is not None:
            chunk_links += links
            current_keys.add(keys[hyp.disease_id])

    links = [*build_kg_links(evidence_facts, state.get("profiles", {}), hyps), *chunk_links]
    rows = build_evidence_rows(facts, state.get("profiles", {}), hyps, state.get("asked", []), links, chunks, state.get("searched", []))
    if rows:
        by_id = {h.disease_id: h for h in hyps}
        await emit_tool_step(ctx, "build_evidence", {"diseases": len(rows), "links": len(links)},
                             "\n\n".join(render_evidence_row(row, by_id[row.disease_id]) for row in rows))
    return {"evidence": [r.model_dump() for r in rows], "evidence_links": [link.model_dump() for link in links], "annotated": sorted(current_keys)}
