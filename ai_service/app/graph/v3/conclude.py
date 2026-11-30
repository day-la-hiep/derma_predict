from typing import Any

from derma_shared.core_prediction import CorePrediction, PatientPresentation, PresentationRole
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.runtime import Runtime

from app.common.clinical_codes import guess_body_site, normalize_code
from app.common.messages import get_dialogue_history
from app.context.agent_context import AgentContext
from app.graph.v3.core_predict import cnn_agreement, render_prediction
from app.graph.v3.deliberate import get_cited_ids
from app.graph.v3.gather import get_latest_message_id
from app.prompt.v3.pre_diagnosis_prompts import ANSWER, DISCLAIMER
from app.reasoning.structured_llm_calls import get_model_for_turn
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import CnnScore, PreDiagnosisState

ASK_HINT = "Nếu bạn không chắc, cứ trả lời \"không rõ\", mình vẫn đối chiếu tiếp với thông tin hiện có."


async def reply(state: PreDiagnosisState, ctx: AgentContext, system: str) -> dict[str, Any]:
    ai = await get_model_for_turn(ctx).ainvoke([SystemMessage(content=system), *get_dialogue_history(state["messages"])])
    return {"messages": [ai]}


def describe_told(facts: list[Fact]) -> str:
    told = [f"{fact.text} ({fact.assertion})" for fact in facts if fact.source != "history"]
    return "; ".join(told)


def build_urgent_context(state: PreDiagnosisState) -> str:
    # Nhánh khẩn: chỉ mức khẩn, dấu hiệu nguy hiểm và lời kể, không đưa tên bệnh cho LLM.
    facts = [Fact.model_validate(x) for x in state.get("facts", [])]
    lines = ["Mức khẩn cấp: KHẨN CẤP — cần đi khám / cấp cứu ngay", "Lý do: có dấu hiệu nguy hiểm, khuyên đi khám/cấp cứu ngay."]
    for red_flag in state.get("red_flags", []):
        lines.append(f"Dấu hiệu nguy hiểm: {red_flag}")
    lines.append(f"Người bệnh đã kể: {describe_told(facts) or '(chưa rõ)'}")
    return "\n".join(lines)


_SUMMARY_ROLES: tuple[tuple[PresentationRole, str], ...] = (
    ("LESION", ""), ("COLOR", "màu "), ("SITE", "ở "),
    ("CONFIGURATION", ""), ("DISTRIBUTION", ""), ("WITH_SYMPTOM", ""),
)


def summarize_presentations(presentations: list[PatientPresentation]) -> str:
    lines: list[str] = []
    for presentation in presentations:
        line = summarize_presentation(presentation)
        if line:
            lines.append(line)
    if not lines:
        return ""
    return "**Những gì mình đã ghi nhận**\n" + "\n".join(lines)


def summarize_presentation(presentation: PatientPresentation) -> str:
    components = presentation.components
    parts: list[str] = []
    for role, prefix in _SUMMARY_ROLES:
        values: list[str] = []
        for component in components:
            if not component.present or component.role != role:
                continue
            value = component.text.removeprefix(prefix)
            if value not in values:
                values.append(value)
        if values:
            parts.append(prefix + ", ".join(values))
    if not parts:
        return ""

    from_image = any(component.source == "image" for component in components)
    speaker = "Từ ảnh, mình ghi nhận" if from_image else "Bạn mô tả"
    line = f"- {speaker} **{' '.join(parts)}**."
    if from_image:
        return line

    absent: list[str] = []
    for component in components:
        if not component.present and component.text not in absent:
            absent.append(component.text)
    if absent:
        line += f" Bạn cho biết không có {', '.join(absent)}."
    return line


def build_turn_hypotheses(payload: dict[str, Any] | None, presentations: list[PatientPresentation], ranking: list[dict[str, Any]],
                          evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ứng viên graph đã hiện cho người bệnh → dạng clinical_service nhận (`disease, code, body_site, confidence, missing, evidence`) cho tab bác sĩ."""
    if not payload:
        return []
    prediction = CorePrediction.model_validate(payload)

    site_by_presentation: dict[str, str] = {}
    for presentation in presentations:
        site_by_presentation[presentation.presentation_id] = ""
        for component in presentation.components:
            if component.role == "SITE" and component.present:
                site_by_presentation[presentation.presentation_id] = component.text
                break
    cites_by_disease = {rank["disease_id"]: rank.get("cites", []) for rank in ranking}
    evidence_by_id = {item["id"]: item for item in evidence}

    hypotheses: list[dict[str, Any]] = []
    for candidate in prediction.candidates:
        match = candidate.match
        book = match.evidence
        site = guess_body_site(site_by_presentation.get(match.patient_presentation_id, ""))

        references = [{"source": "sách (graph đã duyệt)", "text": f"{book.title}, trang PDF {book.original_page}: {book.quote}"[:500],
                       "ref": book.id}]
        for evidence_id in cites_by_disease.get(candidate.disease_id, []):
            item = evidence_by_id.get(evidence_id)
            if not item or item.get("source") == "graph_match":
                continue
            text = f"{item.get('title', '')} {item.get('pages', '')}".strip()[:500]
            references.append({"source": item.get("source", ""), "text": text, "ref": evidence_id})

        # Khớp mẫu sách đủ thành phần mới ở mức "vừa"; không bao giờ "cao" khi chưa có bác sĩ xác nhận.
        confidence = "vừa" if match.coverage == "complete" and not match.contextual else "thấp"
        hypotheses.append({
            "disease": candidate.name,
            "code": normalize_code("", candidate.name).value,
            "body_site": site.value if site else "",
            "confidence": confidence,
            "missing": match.missing,
            "evidence": references,
        })
    return hypotheses


def order_by_ranking(payload: dict[str, Any] | None, ranking: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not payload or not ranking:
        return payload
    position = {rank["disease_id"]: index for index, rank in enumerate(ranking)}
    # ứng viên reflect không xếp hạng đứng sau, giữ thứ tự cũ (sorted ổn định)
    candidates = sorted(payload.get("candidates", []), key=lambda c: position.get(c["disease_id"], len(position)))
    return {**payload, "candidates": candidates}


def render_cnn(scores: list[CnnScore]) -> str:
    scores_by_image: dict[int, list[CnnScore]] = {}
    for score in scores:
        scores_by_image.setdefault(score.get("image_index", 1), []).append(score)
    if not scores_by_image:
        return ""

    lines: list[str] = []
    for image_index in sorted(scores_by_image):
        labels = ", ".join(f"{score['label']} {score['prob']:.0%}" for score in scores_by_image[image_index])
        lines.append(f"- Ảnh {image_index}: {labels}")
    return "**Tín hiệu từ ảnh (mô hình CNN, chỉ để tham khảo)**\n" + "\n".join(lines)


def render_reference(notes: str, evidence: list[dict[str, Any]]) -> str:
    if not notes:
        return ""
    evidence_by_id = {item["id"]: item for item in evidence}
    source_lines: list[str] = []
    for evidence_id in get_cited_ids(notes):
        item = evidence_by_id.get(evidence_id)
        if not item:
            continue
        name = item.get("title") or item.get("source")
        source_lines.append(f"- [{evidence_id}] {name} {item.get('pages', '')}".rstrip())

    text = "**Tham khảo thêm từ giáo trình (chưa đối chiếu graph)**\n" + notes
    if source_lines:
        text += "\n" + "\n".join(source_lines)
    return text


def render_conclusion(state: PreDiagnosisState, ctx: AgentContext) -> str:
    reflection = state.get("reflection") or {}
    ranking = reflection.get("ranking", [])
    evidence = state.get("evidence", [])
    payload = state.get("core_prediction")
    ranked_payload = order_by_ranking(payload, ranking)

    agreement = []
    if payload:
        prediction = CorePrediction.model_validate(payload)
        agreement = cnn_agreement(prediction, state.get("cnn_scores", []), get_latest_message_id(state))
    presentations = [PatientPresentation.model_validate(item) for item in state.get("presentations", [])]

    parts = [
        summarize_presentations(presentations),
        render_prediction(ranked_payload, state.get("urgency") == "soon", agreement),
        render_cnn(state.get("cnn_scores", [])),
        render_reference(reflection.get("reply_notes", ""), evidence),
        DISCLAIMER,
    ]
    ctx.turn_hypotheses = build_turn_hypotheses(ranked_payload, presentations, ranking, evidence)
    return "\n\n".join(part for part in parts if part)


async def finalize(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    if state.get("urgency") == "urgent":
        ctx.turn_hypotheses = []
        out = await reply(state, ctx, ANSWER.format(context=build_urgent_context(state)))
        # câu miễn trừ do code gắn, không phó mặc cho LLM
        text = out["messages"][0].text.replace(DISCLAIMER, "").strip()
        return {"messages": [AIMessage(content=f"{text}\n\n{DISCLAIMER}")]}

    question = state.get("question") or {}
    if state.get("decision") == "ask" and question.get("text"):
        ask = " ".join(part for part in (question.get("reason"), question.get("text")) if part)
        prompt = "\n\n".join(part for part in (question.get("ack"), ask, ASK_HINT) if part)
        return {"messages": [AIMessage(content=prompt)]}
    return {"messages": [AIMessage(content=render_conclusion(state, ctx))]}
