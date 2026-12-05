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
            if role != "LESION":
                continue
            group = f"{source_ref}:lesion:{index}"

        groups.setdefault(group, []).append(PatientComponent(
            fact_id=f"{source_ref}:{index}", role=role, text=fact.text, text_en=fact.text_en,
            present=fact.assertion == "present", source_ref=source_ref, source=fact.source, graph_id=fact.graph_id,
        ))
    return merge_evolved_groups(facts, groups)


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
        for component in candidate.match.matched:
            if component.source != "image":
                continue
            if any((component.source_ref, disease_id) in top_labels for disease_id in [candidate.disease_id, *candidate.ancestor_ids]):
                agreed.append(candidate.disease_id)
                break
    return agreed


def render_prediction(payload: dict[str, Any] | None, cnn_matches: list[str]) -> str:
    result = CorePrediction.model_validate(payload) if payload is not None else None
    if result is None:
        text = "Hiện mình chưa tra được kho tài liệu da liễu để đối chiếu mô tả của bạn."
    elif not result.candidates:
        text = "Mình chưa có đủ dữ kiện khớp với tài liệu để gợi ý bệnh. Nếu bạn quan sát được, hãy mô tả thêm dạng tổn thương, màu và vị trí của từng vùng."
    else:
        lines = ["**Kết quả đối chiếu với tài liệu**"]
        for candidate in result.candidates:
            lines.append(render_candidate(candidate, candidate.disease_id in cnn_matches))
        text = "\n".join(lines)
        text += "\n\nNếu muốn xác định nguyên nhân, bạn có thể mang theo mô tả và ảnh tổn thương (nếu có) khi đi khám da liễu."
    return text


def render_candidate(candidate: DiseaseCandidate, cnn_agrees: bool) -> str:
    match = candidate.match
    book = match.evidence

    observed_texts: list[str] = []
    for component in match.matched:
        if component.text not in observed_texts:
            observed_texts.append(component.text)
    fit = "Có một phần tương đồng" if match.coverage == "partial" else "Có biểu hiện tương đồng"
    from_image = any(component.source == "image" for component in match.matched)
    observation_source = "mô tả từ ảnh" if from_image else "lời kể"

    details: list[str] = []
    if match.missing:
        details.append(f"Mình còn thiếu thông tin về {', '.join(match.missing)} để đối chiếu rõ hơn.")
    if match.contradicted:
        details.append(f"Dữ kiện không khớp với mẫu này: {', '.join(match.contradicted)}.")
    if match.contextual:
        details.append("Mô tả trong tài liệu còn phụ thuộc vào hoàn cảnh áp dụng.")
    if cnn_agrees:
        details.append("CNN cũng xếp bệnh này đầu tiên trên cùng ảnh.")
    detail_text = " ".join(details) + " " if details else ""

    return (f"- **{candidate.name}**. {fit} với {observation_source} **{', '.join(observed_texts)}**. "
            f"{detail_text}*{book.title}*, trang PDF {book.original_page} — “{book.quote}”")
