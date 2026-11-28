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
    return "; ".join(f"{f.text} ({f.assertion})" for f in facts if f.source != "history")


def build_urgent_context(state: PreDiagnosisState) -> str:
    # Nhánh khẩn: chỉ mức khẩn, dấu hiệu nguy hiểm và lời kể, không đưa tên bệnh cho LLM.
    facts = [Fact.model_validate(x) for x in state.get("facts", [])]
    lines = ["Mức khẩn cấp: KHẨN CẤP — cần đi khám / cấp cứu ngay", "Lý do: có dấu hiệu nguy hiểm, khuyên đi khám/cấp cứu ngay."]
    lines += [f"Dấu hiệu nguy hiểm: {f}" for f in state.get("red_flags", [])]
    lines.append(f"Người bệnh đã kể: {describe_told(facts) or '(chưa rõ)'}")
    return "\n".join(lines)


def summarize_presentations(presentations: list[PatientPresentation]) -> str:
    lines: list[str] = []
    role_order: tuple[tuple[PresentationRole, str], ...] = (
        ("LESION", ""), ("COLOR", "màu "), ("SITE", "ở "),
        ("CONFIGURATION", ""), ("DISTRIBUTION", ""), ("WITH_SYMPTOM", ""),
    )
    for presentation in presentations:
        facts = presentation.components
        parts = []
        for role, prefix in role_order:
            values = list(dict.fromkeys(f.text.removeprefix(prefix) for f in facts if f.present and f.role == role))
            if values:
                parts.append(prefix + ", ".join(values))
        if not parts:
            continue
        from_image = any(f.source == "image" for f in facts)
        source = "Từ ảnh, mình ghi nhận" if from_image else "Bạn mô tả"
        line = f"- {source} **{' '.join(parts)}**."
        if not from_image:
            absent = ", ".join(dict.fromkeys(f.text for f in facts if not f.present))
            if absent:
                line += f" Bạn cho biết không có {absent}."
        lines.append(line)
    return "**Những gì mình đã ghi nhận**\n" + "\n".join(lines) if lines else ""


def build_turn_hypotheses(payload: dict[str, Any] | None, presentations: list[PatientPresentation], ranking: list[dict[str, Any]],
                          evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ứng viên graph đã hiện cho người bệnh → dạng clinical_service nhận (`disease, code, body_site, confidence, missing, evidence`) cho tab bác sĩ."""
    prediction = CorePrediction.model_validate(payload) if payload else None
    sites = {p.presentation_id: next((c.text for c in p.components if c.role == "SITE" and c.present), "") for p in presentations}
    cites = {r["disease_id"]: r.get("cites", []) for r in ranking}
    items = {e["id"]: e for e in evidence}
    out: list[dict[str, Any]] = []
    for c in prediction.candidates if prediction else []:
        m, e = c.match, c.match.evidence
        site = guess_body_site(sites.get(m.patient_presentation_id, ""))
        refs = [{"source": "sách (graph đã duyệt)", "text": f"{e.title}, trang PDF {e.original_page}: {e.quote}"[:500], "ref": e.id}]
        refs += [{"source": items[i].get("source", ""), "text": f"{items[i].get('title', '')} {items[i].get('pages', '')}".strip()[:500], "ref": i}
                 for i in cites.get(c.disease_id, []) if i in items and items[i].get("source") != "graph_match"]
        out.append({
            "disease": c.name, "code": normalize_code("", c.name).value, "body_site": site.value if site else "",
            # Khớp mẫu sách đủ thành phần mới ở mức "vừa"; không bao giờ "cao" khi chưa có bác sĩ xác nhận.
            "confidence": "vừa" if m.coverage == "complete" and not m.contextual else "thấp",
            "missing": m.missing, "evidence": refs,
        })
    return out


def order_by_ranking(payload: dict[str, Any] | None, ranking: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not payload or not ranking:
        return payload
    order = {r["disease_id"]: i for i, r in enumerate(ranking)}
    candidates = sorted(payload.get("candidates", []), key=lambda c: order.get(c["disease_id"], len(order)))
    return {**payload, "candidates": candidates}


def render_cnn(scores: list[CnnScore]) -> str:
    by_image: dict[int, list[CnnScore]] = {}
    for s in scores:
        by_image.setdefault(s.get("image_index", 1), []).append(s)
    if not by_image:
        return ""
    lines = [f"- Ảnh {i}: " + ", ".join(f"{s['label']} {s['prob']:.0%}" for s in items) for i, items in sorted(by_image.items())]
    return "**Tín hiệu từ ảnh (mô hình CNN, chỉ để tham khảo)**\n" + "\n".join(lines)


def render_reference(notes: str, evidence: list[dict[str, Any]]) -> str:
    if not notes:
        return ""
    items = {e["id"]: e for e in evidence}
    cited = get_cited_ids(notes)
    sources = [f"- [{c}] {items[c].get('title') or items[c].get('source')} {items[c].get('pages', '')}".rstrip() for c in cited if c in items]
    return "**Tham khảo thêm từ tài liệu và ca bệnh (chưa đối chiếu graph)**\n" + notes + ("\n" + "\n".join(sources) if sources else "")


async def finalize(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    if state.get("urgency") != "urgent":
        question = state.get("question") or {}
        question_text = question.get("text")
        if state.get("decision") == "ask" and question_text:
            ask = " ".join(part for part in (question.get("reason"), question_text) if part)
            prompt = "\n\n".join(part for part in (question.get("ack"), ask, ASK_HINT) if part)
            return {"messages": [AIMessage(content=prompt)]}
        reflection = state.get("reflection") or {}
        payload = state.get("core_prediction")
        prediction = CorePrediction.model_validate(payload) if payload else None
        agreement = cnn_agreement(prediction, state.get("cnn_scores", []), get_latest_message_id(state)) if prediction else []
        text = render_prediction(order_by_ranking(payload, reflection.get("ranking", [])), state.get("urgency") == "soon", agreement)
        presentations = [PatientPresentation.model_validate(item) for item in state.get("presentations", [])]
        summary = summarize_presentations(presentations)
        image = render_cnn(state.get("cnn_scores", []))
        reference = render_reference(reflection.get("reply_notes", ""), state.get("evidence", []))
        runtime.context.turn_hypotheses = build_turn_hypotheses(order_by_ranking(payload, reflection.get("ranking", [])), presentations,
                                                                reflection.get("ranking", []), state.get("evidence", []))
        return {"messages": [AIMessage(content="\n\n".join(part for part in (summary, text, image, reference, DISCLAIMER) if part))]}

    runtime.context.turn_hypotheses = []
    out = await reply(state, runtime.context, ANSWER.format(context=build_urgent_context(state)))
    # câu miễn trừ do code gắn, không phó mặc cho LLM
    text = out["messages"][0].text.replace(DISCLAIMER, "").strip()
    return {"messages": [AIMessage(content=f"{text}\n\n{DISCLAIMER}")]}
