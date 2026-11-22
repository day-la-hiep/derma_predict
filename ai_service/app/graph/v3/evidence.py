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
from app.tools.v3.annotate_guideline import annotate_guideline, get_chunk_facts
from app.tools.v3.build_evidence_table import build_evidence_rows, build_kg_links, get_evidence_facts, get_fact_id, render_evidence_row

logger = logging.getLogger(__name__)


async def _annotate(ctx: AgentContext, hyp: Hypothesis, facts: list[Fact], chunks: list[dict[str, Any]]) -> list[EvidenceLink] | None:
    try:
        return await annotate_guideline(ctx, hyp, facts, chunks)
    except Exception as exc:  # noqa: BLE001  # LLM lỗi: bệnh này chỉ còn bằng chứng đồ thị
        logger.warning("build_evidence: không đối chiếu được guideline cho %s: %s", hyp.disease_id, exc)
        return None


def get_pair_key(disease_id: str, chunk: dict[str, Any], fact: Fact) -> str:
    # một ô (bệnh, đoạn sách, dấu hiệu) đã đánh giá; nội dung đoạn đổi hoặc người bệnh đổi có / không thì là ô mới
    content = hashlib.sha256(json.dumps(chunk.get("text") or "", ensure_ascii=False).encode()).hexdigest()[:12]
    return f"{disease_id}|{chunk['chunk_id']}|{content}|{get_fact_id(fact)}|{fact.assertion}"


def split_pending(disease_id: str, facts: list[Fact], chunks: list[dict[str, Any]], done: set[str]) -> tuple[list[Fact], list[dict[str, Any]], list[str]]:
    """Chỉ phần chưa đánh giá: đoạn còn ô mới, mỗi đoạn chỉ kèm dấu hiệu mới; trả (fact cần gửi, đoạn cần gửi, khoá ô sẽ đánh giá)."""
    pending_chunks: list[dict[str, Any]] = []
    keys: list[str] = []
    needed: dict[str, Fact] = {}
    for chunk in chunks:
        fresh = [facts[i - 1] for i in get_chunk_facts(chunk, facts) if get_pair_key(disease_id, chunk, facts[i - 1]) not in done]
        if not fresh:
            continue
        # đánh dấu đoạn là "ô": LLM chỉ đối chiếu các dấu hiệu mới, kết quả các dấu hiệu cũ của đoạn giữ nguyên
        pending_chunks.append({**chunk, "scope": "cell", "fact_keys": [get_fact_id(f) for f in fresh]})
        keys += [get_pair_key(disease_id, chunk, f) for f in fresh]
        needed.update({get_fact_id(f): f for f in fresh})
    return list(needed.values()), pending_chunks, keys


async def build_evidence(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    facts = [Fact.model_validate(x) for x in state.get("facts", [])]
    hyps = [Hypothesis.model_validate(x) for x in state.get("hypotheses", [])]
    chunks = state.get("chunks", {})
    evidence_facts = get_evidence_facts(facts)

    done = set(state.get("annotated", []))
    fact_by_id = {get_fact_id(f): f for f in evidence_facts}
    chunk_by_ref = {(h.disease_id, str(c["chunk_id"])): c for h in hyps for c in chunks.get(h.disease_id, [])}
    # giữ kết quả cũ của ô còn hiệu lực (bệnh còn ứng viên, đoạn còn đó và chưa đổi nội dung, dấu hiệu còn và chưa đổi có / không)
    chunk_links: list[EvidenceLink] = []
    current_keys: set[str] = set()
    for item in state.get("evidence_links", []):
        link = EvidenceLink.model_validate(item)
        chunk = chunk_by_ref.get((link.disease_id, link.source_ref))
        fact = fact_by_id.get(link.fact_key)
        if link.source_type != "chunk" or chunk is None or fact is None:
            continue
        key = get_pair_key(link.disease_id, chunk, fact)
        if key in done:
            chunk_links.append(link)
            current_keys.add(key)
    # mọi ứng viên đều được đối chiếu sách: cắt theo score thì điểm lại quyết định bệnh nào được đánh giá bằng tài liệu
    plans = {h.disease_id: split_pending(h.disease_id, evidence_facts, chunks.get(h.disease_id, []), done) for h in hyps}
    pending = [h for h in hyps if plans[h.disease_id][1]]
    results = await asyncio.gather(*(_annotate(ctx, h, plans[h.disease_id][0], plans[h.disease_id][1]) for h in pending))
    for hyp, links in zip(pending, results, strict=True):
        # lỗi thì không đánh dấu ô đã xong: lượt sau thử lại
        if links is not None:
            chunk_links += links
            current_keys.update(plans[hyp.disease_id][2])

    links = [*build_kg_links(evidence_facts, state.get("profiles", {}), hyps), *chunk_links]
    rows = build_evidence_rows(facts, state.get("profiles", {}), hyps, state.get("asked", []), links, chunks, state.get("searched", []))
    if rows:
        by_id = {h.disease_id: h for h in hyps}
        await emit_tool_step(ctx, "build_evidence", {"diseases": len(rows), "links": len(links)},
                             "\n\n".join(render_evidence_row(row, by_id[row.disease_id]) for row in rows))
    return {"evidence": [r.model_dump() for r in rows], "evidence_links": [link.model_dump() for link in links], "annotated": sorted(current_keys)}
