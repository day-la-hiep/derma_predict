from typing import Any

from derma_shared.core_prediction import CorePrediction, DiseaseCandidate, PatientComponent, PatientPresentation, PresentationRole

from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import CnnScore

SLOT_ROLES: dict[str, PresentationRole] = {
    "morphology": "LESION",
    "color": "COLOR",
    "configuration": "CONFIGURATION",
    "location": "SITE",
    "distribution": "DISTRIBUTION",
    "symptom": "WITH_SYMPTOM",
    # vảy/vảy tiết là tổn thương thứ phát (Lesion:scale, Lesion:crust); thiếu thì "đóng vảy vàng" không vào graph_match
    "scale": "LESION",
}
# Dữ kiện không thuộc tổn thương nào: so khớp trực tiếp với bệnh qua bảng đường đi của knowledge
FINDING_ROLES: dict[str, PresentationRole] = {**SLOT_ROLES, "duration": "COURSE", "drug": "DRUG", "disease": "HISTORY"}
# Khoá câu hỏi khi chỉ có dữ kiện rời ("da ngứa quá"): hỏi có nổi gì trên da và ở đâu. Không phải nhóm so khớp.
BODY_GROUP = "body"


def image_source_ref(message_id: str, image_index: int) -> str:
    return f"{message_id}:image:{image_index}"


def build_presentations(
    facts: list[Fact], message_id: str, image_keys: list[str] | None = None,
) -> list[PatientPresentation]:
    if not message_id:
        return []
    images = {key: i for i, key in enumerate(image_keys or [], 1)}
    groups: dict[str, list[PatientComponent]] = {}
    for index, fact in enumerate(facts):
        role = SLOT_ROLES.get(fact.slot)
        if not role or fact.assertion not in ("present", "absent"):
            continue
        if not fact.text or not fact.source_ref:
            continue

        if fact.source == "image":
            image_index = images.get(fact.source_ref)
            if image_index is None:
                continue
            source_ref = image_source_ref(message_id, image_index)
            group_key = (fact.presentation_id or "").rpartition(":")[2]
            group = f"{source_ref}:{group_key}" if group_key and group_key != "0" else None
        elif fact.source == "text":
            # Lời kể của mọi lượt trong hội thoại: lượt sau không làm mất tổn thương đã kể.
            source_ref, group = fact.source_ref, fact.presentation_id
        else:
            continue
        if not group:
            # Hình thái thiếu nhóm vẫn tra được riêng, giữ màu/vị trí chưa rõ bên ngoài.
            # dữ kiện rời khác đi theo `build_findings`
            if role != "LESION":
                continue
            group = f"{source_ref}:lesion:{index}"

        groups.setdefault(group, []).append(PatientComponent(
            fact_id=f"{source_ref}:{index}", role=role, text=fact.text, text_en=fact.text_en,
            present=fact.assertion == "present", source_ref=source_ref, source=fact.source, graph_id=fact.graph_id,
        ))
    return merge_evolved_groups(facts, groups)


def build_findings(facts: list[Fact]) -> list[PatientComponent]:
    """Dữ kiện không gắn tổn thương (triệu chứng toàn thân, thời gian, thuốc, bệnh đã có, kể cả tiền sử trong hồ sơ)."""
    findings: list[PatientComponent] = []
    seen: set[tuple[str, str, bool]] = set()
    for index, fact in enumerate(facts):
        role = FINDING_ROLES.get(fact.slot)
        if not role or not fact.text:
            continue
        # hồ sơ cũ chỉ lấy thuốc / bệnh đã có: triệu chứng, vị trí của đợt trước không phải dữ kiện của đợt này
        if fact.source == "history" and fact.slot not in ("drug", "disease"):
            continue
        # dữ kiện của tổn thương đã nằm trong nhóm; ảnh luôn mô tả một tổn thương nên không có dữ kiện rời
        if fact.slot in SLOT_ROLES and (fact.presentation_id or role == "LESION" or fact.source != "text"):
            continue
        # thuốc / bệnh "đã từng" vẫn là dữ kiện có (vd đã dùng thuốc trước khi phát ban); tiền sử gia đình không tính cho người bệnh
        if fact.assertion == "history" and fact.slot in ("drug", "disease"):
            present = True
        elif fact.assertion in ("present", "absent"):
            present = fact.assertion == "present"
        else:
            continue
        key = (role, fact.text.lower(), present)
        if key in seen:
            continue
        seen.add(key)
        source_ref = f"history:{fact.source_ref}" if fact.source == "history" else fact.source_ref
        findings.append(PatientComponent(
            fact_id=f"{source_ref}:finding:{index}", role=role, text=fact.text, text_en=fact.text_en, present=present,
            source_ref=source_ref, source="text", graph_id=fact.graph_id,
        ))
    return findings


def merge_evolved_groups(facts: list[Fact], groups: dict[str, list[PatientComponent]]) -> list[PatientPresentation]:
    """Tổn thương đổi hình thái (mụn nước -> vảy tiết) mang theo dữ kiện của trạng thái trước khi so khớp: sách mô tả cả diễn tiến."""
    # Nhóm cũ đã gộp vào nhóm mới thì bỏ, để tóm tắt và so khớp không lặp cùng một tổn thương hai lần.
    # shortcut: chỉ gộp một bước (cũ -> mới), chưa đi hết chuỗi nhiều lần biến đổi; cần thì lặp theo evolves_from.
    merged_groups: set[str] = set()
    for fact in facts:
        new_group, old_group = fact.presentation_id, fact.evolves_from
        if new_group not in groups or old_group not in groups or new_group == old_group:
            continue
        seen = {(component.role, component.text) for component in groups[new_group]}
        for component in groups[old_group]:
            if (component.role, component.text) not in seen:
                seen.add((component.role, component.text))
                groups[new_group].append(component)
        merged_groups.add(old_group)

    presentations: list[PatientPresentation] = []
    for group, components in groups.items():
        if group not in merged_groups:
            presentations.append(PatientPresentation(presentation_id=group, components=components))
    return presentations


def cnn_agreement(prediction: CorePrediction, scores: list[CnnScore], message_id: str) -> list[str]:
    """Ứng viên graph khớp trên một ảnh mà CNN cũng xếp hạng 1 cho chính ảnh đó (CNN ra nhóm thì ứng viên là bệnh con cũng tính)."""
    top_labels: set[tuple[str, str]] = set()
    for score in scores:
        if "image_index" not in score or not score["disease_id"] or score.get("rank", 1) != 1:
            continue
        top_labels.add((image_source_ref(message_id, score["image_index"]), score["disease_id"]))

    agreed: list[str] = []
    for candidate in prediction.candidates:
        for item in candidate.matches:
            if item.source != "image" or not item.agrees:
                continue
            if any((item.source_ref, disease_id) in top_labels for disease_id in [candidate.disease_id, *candidate.ancestor_ids]):
                agreed.append(candidate.disease_id)
                break
    return agreed


def render_prediction(payload: dict[str, Any] | None, cnn_matches: list[str], has_reference: bool = False) -> str:
    result = CorePrediction.model_validate(payload) if payload is not None else None
    if result is None:
        return "Hiện mình chưa tra cứu được tài liệu da liễu, bạn thử lại sau ít phút nhé."
    if not result.candidates and has_reference:
        # phần tham khảo từ sách hiện ngay bên dưới: không nói "chưa đủ dữ kiện" kẻo người bệnh thấy mâu thuẫn
        return "Từ mô tả hiện tại, mình chưa thấy trùng khớp rõ với một bệnh cụ thể nào trong tài liệu, nên chưa gợi ý tên bệnh. Dưới đây là một số thông tin liên quan để bạn tham khảo."
    if not result.candidates:
        return ("Mình chưa đủ thông tin để gợi ý bệnh cụ thể. Bạn có thể kể thêm vùng da đó trông thế nào "
                "(nốt, mảng, mụn nước, bong vảy...), màu gì và ở đâu không?")
    lines = ["**Mô tả của bạn có điểm giống với**"]
    for candidate in result.candidates:
        lines.append(render_candidate(candidate, candidate.disease_id in cnn_matches))
    lines.append("\nĐây chỉ là các khả năng để bạn tham khảo. Khi đi khám da liễu, bạn có thể mang theo mô tả và ảnh vùng da (nếu có) để bác sĩ xem.")
    return "\n".join(lines)


def render_candidate(candidate: DiseaseCandidate, cnn_agrees: bool) -> str:
    match = candidate.match
    book = candidate.evidence

    observed_texts: list[str] = []
    conflicting_texts: list[str] = []
    for item in candidate.matches:
        # người bệnh nói "không có" đúng như sách cũng tính là khớp nhưng không liệt kê
        if item.agrees and item.present and item.text not in observed_texts:
            observed_texts.append(item.text)
        if not item.agrees and item.text not in conflicting_texts:
            conflicting_texts.append(item.text)
    fit = "giống" if match and match.coverage == "complete" else "giống một phần"
    from_image = any(item.source == "image" for item in candidate.matches if item.agrees)
    observation_source = "những gì thấy trong ảnh" if from_image else "những gì bạn kể"

    details: list[str] = []
    if match and match.missing:
        details.append(f"Nếu biết thêm về {', '.join(match.missing)}, mình sẽ so sánh được chính xác hơn.")
    if conflicting_texts:
        details.append(f"Một số điểm chưa giống mô tả trong tài liệu: {', '.join(conflicting_texts)}.")
    if match and match.contextual:
        details.append("Mô tả này trong tài liệu chỉ áp dụng trong một số hoàn cảnh nhất định.")
    if cnn_agrees:
        details.append("Phần phân tích ảnh tự động cũng nghiêng về khả năng này.")
    detail_text = " " + " ".join(details) if details else ""

    return (f"- **{candidate.name}**: {fit} với {observation_source} (**{', '.join(observed_texts)}**).{detail_text}\n"
            f"  Nguồn: *{book.title}*, trang PDF {book.original_page} — “{book.quote}”")
