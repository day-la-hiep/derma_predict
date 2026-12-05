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
