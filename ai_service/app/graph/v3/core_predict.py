from typing import Any

from derma_shared.core_prediction import CorePrediction, PatientComponent, PatientPresentation, PresentationRole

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
    # Tổn thương đổi hình thái (mụn nước -> vảy tiết) mang theo dữ kiện của trạng thái trước khi so khớp: sách mô tả cả diễn tiến.
    # Nhóm cũ đã gộp vào nhóm mới thì bỏ, để tóm tắt và so khớp không lặp cùng một tổn thương hai lần.
    # shortcut: chỉ gộp một bước (cũ -> mới), chưa đi hết chuỗi nhiều lần biến đổi; cần thì lặp theo evolves_from.
    merged: set[str] = set()
    for fact in facts:
        new, old = fact.presentation_id, fact.evolves_from
        if new in groups and old in groups and new != old:
            seen = {(c.role, c.text) for c in groups[new]}
            for component in groups[old]:
                if (component.role, component.text) not in seen:
                    seen.add((component.role, component.text))
                    groups[new].append(component)
            merged.add(old)
    return [PatientPresentation(presentation_id=group, components=items) for group, items in groups.items() if group not in merged]


def cnn_agreement(prediction: CorePrediction, scores: list[CnnScore], message_id: str) -> list[str]:
    top_labels = {
        (image_source_ref(message_id, item["image_index"]), item["disease_id"])
        for item in scores if "image_index" in item and item["disease_id"] and item.get("rank", 1) == 1
    }
    return [
        candidate.disease_id for candidate in prediction.candidates
        if any(
            fact.source == "image" and (fact.source_ref, candidate.disease_id) in top_labels
            for fact in candidate.match.matched
        )
    ]


def render_prediction(payload: dict[str, Any] | None, soon: bool, cnn_matches: list[str]) -> str:
    result = CorePrediction.model_validate(payload) if payload is not None else None
    if result is None:
        text = "Hiện mình chưa tra được kho tài liệu da liễu để đối chiếu mô tả của bạn."
    elif not result.candidates:
        text = "Mình chưa có đủ dữ kiện khớp với tài liệu để gợi ý bệnh. Nếu bạn quan sát được, hãy mô tả thêm dạng tổn thương, màu và vị trí của từng vùng."
    else:
        lines = ["**Kết quả đối chiếu với tài liệu**"]
        for item in result.candidates:
            match = item.match
            observed = ", ".join(dict.fromkeys(fact.text for fact in match.matched))
            fit = "Có một phần tương đồng" if match.coverage == "partial" else "Có biểu hiện tương đồng"
            from_image = any(fact.source == "image" for fact in match.matched)
            observation_source = "mô tả từ ảnh" if from_image else "lời kể"
            source = match.evidence
            details = []
            if match.missing:
                details.append(f"Mình còn thiếu thông tin về {', '.join(match.missing)} để đối chiếu rõ hơn.")
            if match.contextual:
                details.append("Mô tả trong tài liệu còn phụ thuộc vào hoàn cảnh áp dụng.")
            if item.disease_id in cnn_matches:
                details.append("CNN cũng xếp bệnh này đầu tiên trên cùng ảnh.")
            lines.append(
                f"- **{item.name}**. {fit} với {observation_source} **{observed}**. "
                f"{' '.join(details) + ' ' if details else ''}"
                f"*{source.title}*, trang PDF {source.original_page} — “{source.quote}”"
            )
        text = "\n".join(lines)
        if not soon:
            text += "\n\nNếu muốn xác định nguyên nhân, bạn có thể mang theo mô tả và ảnh tổn thương (nếu có) khi đi khám da liễu."
    if soon:
        text += "\n\nBạn nên đi khám sớm để bác sĩ đánh giá trực tiếp."
    return text
