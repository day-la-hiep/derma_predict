import asyncio
import hashlib
import logging
from typing import Any

from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.diagnosis import EvidenceRow, Hypothesis
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.graph.v3.revise import MAX_REVISIONS, get_book_candidates, get_revision_plan
from app.tools.v3.reason_cot import Reasoning, reason_cot
from app.tools.v3.red_flag_rules import check_red_flags, get_drug_flags, get_urgency
from app.tools.v3.select_discriminator import select_discriminator
from app.tools.v3.verify_claims import cap_confidence, has_enough_support, verify_claims
from app.tools.v3.write_report import build_ranking

logger = logging.getLogger(__name__)
_CONFIDENCE = {"cao": 2, "vừa": 1, "thấp": 0}


MAX_RETRIEVAL_ROUNDS = 1
MAX_QUESTION_ROUNDS = 3
REFLECTION_TIMEOUT_SECONDS = 90
RETRY_HINT = ("Mỗi bệnh trong bảng phải có một mục per_disease, disease_id là mã dạng D1, D2… như trong bảng. "
              "CHỈ chép nguyên văn các mã trong ngoặc vuông thuộc chính bệnh đang xét. Không dùng mã không có trong bảng.")
def fix_disease_ids(reasoning: Reasoning, hypotheses: list[Hypothesis]) -> Reasoning:
    """Model đôi khi ghi tên bệnh thay mã ("psoriasis"); temperature 0 nên thử lại cũng ra y hệt, map tên → mã trước khi kiểm."""
    by_name = {h.name.strip().lower(): h.disease_id for h in hypotheses}
    items = []
    for item in reasoning.per_disease:
        disease_id = by_name.get(item.disease_id.strip().lower())
        if disease_id:
            logger.warning("reflect: model ghi tên '%s' thay mã, đổi thành %s", item.disease_id, disease_id)
            item = item.model_copy(update={"disease_id": disease_id})
        items.append(item)
    return reasoning.model_copy(update={"per_disease": items})


def choose_question(reasoning: Reasoning, candidate: dict[str, Any] | None, state: PreDiagnosisState) -> dict[str, Any]:
    if candidate and candidate.get("kind") == "conflict" and candidate.get("node_id") not in state.get("asked", []):
        return candidate
    text = reasoning.question.strip()
    asked_text = {" ".join(item.lower().split()) for item in state.get("questions_asked", [])}
    if text and " ".join(text.lower().split()) not in asked_text:
        key = hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()[:16]
        question = {"node_id": f"reflect:{key}", "text": text, "kind": "reflect"}
        if question["node_id"] not in state.get("asked", []):
            return question
    if candidate and candidate.get("node_id") not in state.get("asked", []):
        return candidate
    return {}


async def reflect(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    facts = [Fact.model_validate(item) for item in state.get("facts", [])]
    hypotheses = [Hypothesis.model_validate(item) for item in state.get("hypotheses", [])]
    rows = [EvidenceRow.model_validate(item) for item in state.get("evidence", [])]
    flags = check_red_flags(facts, hypotheses, state.get("recent_drugs", []))
    if get_urgency(flags) == "urgent":
        return {"decision": "finalize", "finish_reason": "urgent", "urgency": "urgent", "ranking": [], "claims": [],
                "reflection": {}, "question": {}, "red_flags": [f"{flag['name']}: {flag['reason']}" for flag in flags]}
    try:
        flags += await get_drug_flags(facts, state.get("recent_drugs", []), hypotheses)
    except Exception as exc:
        logger.warning("reflect: không lấy được ghi chú thuốc: %s", exc)
    candidate = await select_discriminator(facts, state.get("ambiguous", []), hypotheses, rows, state.get("asked", []))
    rounds = state.get("rounds", 0)
    attempts = state.get("retrieval_attempts", 0)
    revisions = state.get("revisions", 0)
    book_candidates = await get_book_candidates(state, hypotheses) if revisions < MAX_REVISIONS else []
    candidate_names = [c["name"] for c in book_candidates]
    decision_context = (f"Đã hỏi {rounds}/{MAX_QUESTION_ROUNDS} lượt; đã tra bổ sung {attempts}/{MAX_RETRIEVAL_ROUNDS} vòng; "
                        f"đã sửa danh sách giả thuyết {revisions}/{MAX_REVISIONS} vòng. "
                        f"Câu đã hỏi: {state.get('questions_asked', [])}. "
                        f"Câu hỏi graph gợi ý (không bắt buộc chọn): {candidate or {}}.")
    reasoning = Reasoning()
    failed = False
    deadline = asyncio.get_running_loop().time() + REFLECTION_TIMEOUT_SECONDS
    try:
        if rows:
            reasoning = await asyncio.wait_for(
                reason_cot(runtime.context, facts, hypotheses, rows, state.get("cnn_scores", []), decision_context=decision_context,
                           candidates=candidate_names),
                timeout=max(0.0, deadline - asyncio.get_running_loop().time()),
            )
    except Exception as exc:
        logger.warning("reflect: không đánh giá được bằng chứng: %s", exc)
        failed = True
    reasoning = fix_disease_ids(reasoning, hypotheses)
    ranked, claims = verify_claims(reasoning, rows)
    # model bỏ trống per_disease (đo thật: lý do ghi "tương quan rất cao" mà danh sách rỗng) cũng thử lại, như khi mã sai hết
    if rows and not ranked and not failed:
        try:
            reasoning = await asyncio.wait_for(
                reason_cot(runtime.context, facts, hypotheses, rows, state.get("cnn_scores", []),
                           retry_hint=RETRY_HINT, decision_context=decision_context, candidates=candidate_names),
                timeout=max(0.0, deadline - asyncio.get_running_loop().time()),
            )
            reasoning = fix_disease_ids(reasoning, hypotheses)
            ranked, claims = verify_claims(reasoning, rows)
        except Exception as exc:
            logger.warning("reflect: thử lại lỗi: %s", exc)
            failed = True
    ranked = cap_confidence(ranked, rows)
    ranked.sort(key=lambda item: _CONFIDENCE[item.confidence], reverse=True)
    question = choose_question(reasoning, candidate, state)
    leading_id = ranked[0].disease_id if ranked else hypotheses[0].disease_id if hypotheses else None
    top = next((row for row in rows if row.disease_id == leading_id), None)
    known = {fact.node_id for fact in facts if fact.node_id}
    conflict = bool(top and known.intersection(top.source_conflicts)) or reasoning.evidence_status == "conflicting"
    sufficient = bool(ranked and ranked[0].confidence == "cao" and reasoning.evidence_status == "adequate"
                      and top and has_enough_support(top)
                      and not reasoning.need_more and not conflict and not failed)
    decision, finish_reason = "finalize", "insufficient"
    revision_plan: dict[str, Any] = {}
    if failed:
        finish_reason = "reflection_failed"
    elif reasoning.decision == "finalize" and sufficient:
        finish_reason = "sufficient"
    elif rounds >= MAX_QUESTION_ROUNDS:
        finish_reason = "budget_exhausted"
    elif reasoning.decision == "revise" and revisions < MAX_REVISIONS and (plan := get_revision_plan(reasoning, facts, hypotheses, rows))["add"]:
        # chỉ mở vòng khi có bệnh mới đủ căn cứ; chỉ bỏ bệnh mà không thêm thì không cần tra lại, xử lý như kết luận
        decision, finish_reason = "revise", ""
        revision_plan = plan
    elif reasoning.decision == "retrieve_more" and attempts < MAX_RETRIEVAL_ROUNDS and reasoning.retrieval_queries:
        decision, finish_reason = "retrieve_more", ""
    elif question:
        decision, finish_reason = "ask", ""
    elif conflict:
        finish_reason = "conflict"
    result: dict[str, Any] = {
        "decision": decision, "finish_reason": finish_reason, "question": question,
        "reflection": {**reasoning.model_dump(), "per_disease": [item.model_dump() for item in ranked]},
        "ranking": build_ranking(ranked, hypotheses), "claims": [claim.model_dump() for claim in claims],
        "urgency": get_urgency(flags), "red_flags": [f"{flag['name']}: {flag['reason']}" for flag in flags],
        "revision_plan": revision_plan, "book_candidates": book_candidates,
    }
    lines = [f"Quyết định: {decision}; lý do kết thúc: {finish_reason or 'chưa kết thúc'}",
             f"Đánh giá: {reasoning.evidence_status}; {reasoning.decision_reason}"]
    lines += [f"{index}. {item.disease_id} — {item.confidence}: {item.summary}" for index, item in enumerate(ranked, 1)]
    if question and decision == "ask":
        lines.append(f"Câu hỏi tiếp: {question['text']}")
    if decision == "revise":
        lines.append(f"Sửa giả thuyết: thêm {[a['name'] for a in revision_plan['add']]}, bỏ {revision_plan['drop']}")
    await emit_tool_step(runtime.context, "reflect", {"decision": decision, "finish_reason": finish_reason}, "\n".join(lines))
    return result


def route_after_reflect(state: PreDiagnosisState) -> str:
    return {"ask": "ask", "retrieve_more": "retrieve_more", "revise": "revise"}.get(state.get("decision", "finalize"), "answer")
