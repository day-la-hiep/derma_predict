import logging
from typing import Any

from derma_shared.core_prediction import CorePrediction, PatientComponent, PatientPresentation, PresentationRole
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.runtime import Runtime

from app.common.clinical_codes import guess_body_site, normalize_code
from app.context.agent_context import AgentContext
from app.graph.v3.core_predict import cnn_agreement, render_prediction
from app.common.messages import get_dialogue_history
from app.graph.v3.deliberate import get_cited_ids, keep_known_cites
from app.reasoning.structured_llm_calls import get_model_for_turn
from app.graph.v3.gather import get_latest_message_id
from app.prompt.v3.pre_diagnosis_prompts import DISCLAIMER
from app.state.v3.pre_diagnosis_state import CnnScore, PreDiagnosisState, QuestionCandidate

logger = logging.getLogger(__name__)

COMPOSE_SYSTEM = """Bạn là trợ lý tư vấn da liễu đang nhắn tin trả lời người bệnh (người không học y). Xưng "mình", gọi "bạn".
Viết tự nhiên, ân cần như nhân viên y tế nhắn tin: câu ngắn, từ thông thường, không dùng tiêu đề kiểu báo cáo. Thuật ngữ cần dùng thì giải thích ngắn trong ngoặc.
Dựa trên dữ liệu bên dưới, viết một tin nhắn:
- Có mục "Câu hỏi của bạn ấy": mở đầu bằng câu trả lời thẳng cho câu hỏi đó theo tài liệu. Tài liệu không đề cập thì nói thật là tài liệu hiện có chưa nói tới và gợi ý hỏi bác sĩ; không tự trả lời bằng hiểu biết riêng.
- Bạn ấy có kể triệu chứng: nhắc ngắn điều đã kể và nói điều tài liệu cho thấy. Bạn ấy chỉ hỏi mà không kể triệu chứng thì không nói về "khả năng bệnh" hay "chưa gợi ý được bệnh".
- Cuối cùng {rule}

Ràng buộc bắt buộc:
- Khi nói bạn ấy có thể mắc bệnh gì: chỉ được nêu bệnh trong mục "Khả năng gần nhất trong tài liệu đã duyệt", luôn ở dạng khả năng ("có thể", "gần với"), không khẳng định. Mục đó trống mà bạn ấy có kể triệu chứng thì nói rõ là chưa gợi ý được bệnh cụ thể. Bệnh bạn ấy tự hỏi tới thì được nhắc tên khi trả lời câu hỏi, nhưng không suy ra là bạn ấy mắc.
- Chỉ dùng thông tin trong dữ liệu dưới đây. Không thêm triệu chứng bạn ấy chưa kể. Câu hỏi về điều trị: chỉ nói hướng chung theo tài liệu, không kê tên thuốc kèm liều, và khuyên đi khám để được kê đơn.
- Câu dựa vào tài liệu thì đặt mã nguồn [E#] ở cuối câu, chỉ dùng mã có trong dữ liệu.
- Kết quả phân tích ảnh tự động (nếu có) chỉ để tham khảo; nói rõ như vậy khi nhắc tới.
- Không nhắc graph, CNN, mã S#, "ứng viên", "mức A/B/C" hay cách hệ thống hoạt động.
- Không viết câu miễn trừ trách nhiệm, hệ thống tự thêm.
- Không mở đầu bằng lời chào ("Chào bạn"); đây là tin nhắn tiếp nối trong cuộc trò chuyện.
Độ dài khoảng 80-200 từ; được dùng vài gạch đầu dòng ngắn khi liệt kê các khả năng.

{context}"""
ASK_RULE = "kết thúc bằng câu hỏi trong mục \"Câu cần hỏi\": nói ngắn vì sao cần biết, hỏi đúng một ý đó, giữ các lựa chọn ví dụ để bạn ấy dễ trả lời, và nhắc rằng không chắc thì cứ trả lời \"không rõ\"."
CLOSE_RULE = "kết thúc bằng một lời khuyên thực tế (nên theo dõi gì, khi nào nên đi khám da liễu)."

ASK_HINT = "Nếu bạn không chắc thì cứ trả lời \"không rõ\" nhé, mình vẫn tiếp tục với thông tin hiện có."


_SUMMARY_ROLES: tuple[tuple[PresentationRole, str], ...] = (
    ("LESION", ""), ("COLOR", "màu "), ("SITE", "ở "), ("CONFIGURATION", ""), ("DISTRIBUTION", ""),
)


def summarize_presentations(presentations: list[PatientPresentation]) -> str:
    lines: list[str] = []
    for presentation in presentations:
        line = summarize_presentation(presentation)
        if line:
            lines.append(line)
    if not lines:
        return ""
    return "**Mình đã ghi nhận**\n" + "\n".join(lines)


def get_present_texts(components: list[PatientComponent], role: PresentationRole) -> list[str]:
    texts: list[str] = []
    for component in components:
        if component.present and component.role == role and component.text not in texts:
            texts.append(component.text)
    return texts


def summarize_presentation(presentation: PatientPresentation) -> str:
    components = presentation.components
    lesions = get_present_texts(components, "LESION")
    parts: list[str] = []
    for role, prefix in _SUMMARY_ROLES:
        values: list[str] = []
        for value in get_present_texts(components, role):
            value = value.removeprefix(prefix)
            # "mẩn đỏ" đã chứa màu: không lặp thành "mẩn đỏ màu đỏ"
            if role == "COLOR" and any(value in lesion for lesion in lesions):
                continue
            values.append(value)
        if values:
            parts.append(prefix + ", ".join(values))
    symptoms = ", ".join(get_present_texts(components, "WITH_SYMPTOM"))
    if not parts and not symptoms:
        return ""

    # có tổn thương: "dát đỏ ở tay, kèm ngứa"; chỉ có triệu chứng: "ngứa ở mặt"
    if lesions:
        description = " ".join(parts) + (f", kèm {symptoms}" if symptoms else "")
    else:
        description = " ".join(part for part in (symptoms, *parts) if part)

    from_image = any(component.source == "image" for component in components)
    speaker = "Trong ảnh có" if from_image else "Bạn kể"
    line = f"- {speaker} **{description}**."
    if from_image:
        return line

    absent: list[str] = []
    for component in components:
        if not component.present and component.text not in absent:
            absent.append(component.text)
    if absent:
        line += f" Không có {', '.join(absent)}."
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
        book = candidate.evidence
        site = guess_body_site(site_by_presentation.get(match.patient_presentation_id, "")) if match else None

        references = [{"source": "sách (graph đã duyệt)", "text": f"{book.title}, trang PDF {book.original_page}: {book.quote}"[:500],
                       "ref": book.id}]
        for evidence_id in cites_by_disease.get(candidate.disease_id, []):
            item = evidence_by_id.get(evidence_id)
            if not item or item.get("source") == "graph_match":
                continue
            text = f"{item.get('title', '')} {item.get('pages', '')}".strip()[:500]
            references.append({"source": item.get("source", ""), "text": text, "ref": evidence_id})

        # Khớp trọn một mẫu biểu hiện của sách mới ở mức "vừa" (khớp rời qua đường đi khác chưa đủ); không bao giờ "cao" khi chưa có bác sĩ xác nhận.
        confidence = "vừa" if match and match.coverage == "complete" and not match.contextual else "thấp"
        hypotheses.append({
            "disease": candidate.name,
            "code": normalize_code("", candidate.name).value,
            "body_site": site.value if site else "",
            "confidence": confidence,
            "missing": match.missing if match else [],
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
    return "**Phân tích ảnh tự động (máy dự đoán, chỉ để tham khảo)**\n" + "\n".join(lines)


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

    text = "**Thông tin tham khảo từ tài liệu y khoa**\n" + notes
    if source_lines:
        text += "\n\nNguồn:\n" + "\n".join(source_lines)
    return text


def render_question(question: QuestionCandidate) -> str:
    ask = " ".join(part for part in (question.get("reason"), question.get("text")) if part)
    return f"**Mình muốn hỏi thêm một chút**\n{ask}\n\n{ASK_HINT}"


def render_conclusion(state: PreDiagnosisState, question: QuestionCandidate | None = None) -> str:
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
    reply_notes = reflection.get("reply_notes", "")

    parts = [
        summarize_presentations(presentations),
        render_prediction(ranked_payload, agreement, has_reference=bool(reply_notes)),
        render_cnn(state.get("cnn_scores", [])),
        render_reference(reply_notes, evidence),
        render_question(question) if question else "",
        DISCLAIMER,
    ]
    return "\n\n".join(part for part in parts if part)


def build_compose_context(state: PreDiagnosisState, question: QuestionCandidate | None) -> str:
    reflection = state.get("reflection") or {}
    evidence = state.get("evidence", [])
    payload = order_by_ranking(state.get("core_prediction"), reflection.get("ranking", []))
    presentations = [PatientPresentation.model_validate(item) for item in state.get("presentations", [])]

    lines = ["## Bạn ấy đã kể"]
    for presentation in presentations:
        line = summarize_presentation(presentation)
        if line:
            lines.append(line)
    findings = [PatientComponent.model_validate(item) for item in state.get("findings", [])]
    if findings:
        lines.append("- Khác: " + "; ".join(f.text if f.present else f"không {f.text}" for f in findings))
    if len(lines) == 1:
        lines.append("- (chưa kể triệu chứng nào)")

    questions = state.get("questions", [])
    if questions:
        lines.append("\n## Câu hỏi của bạn ấy")
        lines.extend(f"- {question}" for question in questions)

    lines.append("\n## Khả năng gần nhất trong tài liệu đã duyệt (chỉ được nêu các bệnh này)")
    candidates = CorePrediction.model_validate(payload).candidates if payload else []
    if not candidates:
        lines.append("- (không có)")
    evidence_id_by_key = {item["key"]: item["id"] for item in evidence}
    for candidate in candidates:
        agreed = sorted({item.text for item in candidate.matches if item.agrees and item.present})
        disagreed = sorted({item.text for item in candidate.matches if not item.agrees})
        match = candidate.match
        fit = "khớp đủ một mẫu biểu hiện" if match and match.coverage == "complete" else "khớp một phần"
        line = f"- {candidate.name}: {fit}; điểm giống: {', '.join(agreed) or '—'}"
        if match and match.missing:
            line += f"; còn thiếu thông tin: {', '.join(match.missing)}"
        if disagreed:
            line += f"; điểm không giống: {', '.join(disagreed)}"
        evidence_id = evidence_id_by_key.get(f"graph:{candidate.disease_id}", "")
        lines.append(f"{line}; tài liệu [{evidence_id}]: “{candidate.evidence.quote}”")

    notes = reflection.get("reply_notes", "")
    if notes:
        lines.append(f"\n## Ghi chú tham khảo đã soạn từ tài liệu\n{notes}")
    if evidence:
        lines.append("\n## Đoạn tài liệu")
        for item in evidence:
            if item.get("source") == "patient_context":
                continue
            lines.append(f"- {item['id']} {item.get('title', '')} {item.get('pages', '')}: {item.get('text', '')[:300]}")
    cnn = render_cnn(state.get("cnn_scores", []))
    if cnn:
        lines.append(f"\n## Phân tích ảnh tự động\n{cnn.split(chr(10), 1)[1]}")
    if question:
        lines.append(f"\n## Câu cần hỏi\n- Vì sao: {question.get('reason', '')}\n- Câu hỏi: {question.get('text', '')}")
    return "\n".join(lines)


def render_sources(text: str, evidence: list[dict[str, Any]]) -> str:
    evidence_by_id = {item["id"]: item for item in evidence}
    lines: list[str] = []
    for evidence_id in get_cited_ids(text):
        item = evidence_by_id.get(evidence_id)
        if item:
            lines.append(f"- [{evidence_id}] {item.get('title') or item.get('source')} {item.get('pages', '')}".rstrip())
    if not lines:
        return ""
    return "**Nguồn tham khảo**\n" + "\n".join(lines)


async def compose_reply(state: PreDiagnosisState, ctx: AgentContext, question: QuestionCandidate | None) -> str:
    evidence = state.get("evidence", [])
    system = COMPOSE_SYSTEM.replace("{rule}", ASK_RULE if question else CLOSE_RULE)
    system = system.replace("{context}", build_compose_context(state, question))
    reply = await get_model_for_turn(ctx).ainvoke([SystemMessage(content=system), *get_dialogue_history(state["messages"])])
    text = keep_known_cites(reply.text.strip(), {item["id"] for item in evidence})
    if not text:
        raise ValueError("model trả lời rỗng")
    # nguồn và câu miễn trừ do code thêm để luôn có, không phụ thuộc model
    return "\n\n".join(part for part in (text, render_sources(text, evidence), DISCLAIMER) if part)


def render_fallback(state: PreDiagnosisState, question: QuestionCandidate | None) -> str:
    if state.get("questions") and not state.get("presentations") and not state.get("findings"):
        # chỉ hỏi kiến thức: không có gì để đối chiếu, chỉ còn phần reflect đã soạn từ tài liệu
        notes = (state.get("reflection") or {}).get("reply_notes", "")
        reference = render_reference(notes, state.get("evidence", []))
        reply = reference or "Hiện mình chưa tìm được thông tin trả lời câu hỏi này trong tài liệu, bạn nên hỏi trực tiếp bác sĩ da liễu nhé."
        return f"{reply}\n\n{DISCLAIMER}"
    payload = state.get("core_prediction") or {}
    if question and not payload.get("candidates"):
        ask = " ".join(part for part in (question.get("reason"), question.get("text")) if part)
        return "\n\n".join(part for part in (question.get("ack"), ask, ASK_HINT) if part)
    return render_conclusion(state, question)


async def finalize(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    question = state.get("question") or {}
    asking = state.get("decision") == "ask" and bool(question.get("text"))
    reflection = state.get("reflection") or {}
    ranking = reflection.get("ranking", [])
    presentations = [PatientPresentation.model_validate(item) for item in state.get("presentations", [])]
    ranked_payload = order_by_ranking(state.get("core_prediction"), ranking)
    ctx.turn_hypotheses = build_turn_hypotheses(ranked_payload, presentations, ranking, state.get("evidence", []))

    try:
        content = await compose_reply(state, ctx, question if asking else None)
    except Exception as exc:  # noqa: BLE001
        logger.error("answer: model không viết được câu trả lời, dùng mẫu soạn sẵn: %s", exc)
        content = render_fallback(state, question if asking else None)
    asks_in_row = state.get("asks_in_row", 0) + 1 if asking else 0
    return {"messages": [AIMessage(content=content)], "asks_in_row": asks_in_row}
