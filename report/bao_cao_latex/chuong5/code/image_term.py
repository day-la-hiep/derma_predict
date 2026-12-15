# lấy xác suất CNN của bệnh; CNN không có lớp cho bệnh thì coi như đoán ngẫu nhiên
def get_cnn_probability(graph_ids: list[str], scores: list[CnnScore]) -> tuple[float, CnnScore | None]:
    # ...
    matched = [score for score in scores if set(score.disease_ids) & set(graph_ids)]
    if not matched:
        return 1 / len(scores), None
    best = max(matched, key=lambda score: score.confidence)
    return best.confidence, best


# gộp điểm đồ thị (chuẩn hoá về 0-1) với xác suất ảnh
def blend_scores(graph_score: float, probability: float, max_graph: float, has_image: bool) -> float:
    graph_part = max(graph_score, 0.0) / max_graph if max_graph > 0 else 0.0
    return GRAPH_SHARE * graph_part + (1 - GRAPH_SHARE) * probability if has_image else graph_part

# ...
    max_graph = max((c.score for c in prediction.candidates), default=0.0)
    entries = [(c, *get_cnn_probability(graph_ids[c.disease_id], cnn_scores)) for c in prediction.candidates]
    for label in get_unlisted_labels(cnn_scores, list(graph_ids.values())):
        # ...
        entries.append((placeholder, label.confidence, label))
    blended = {c.disease_id: blend_scores(c.score, p, max_graph, bool(cnn_scores)) for c, p, _ in entries}
    # bằng điểm thì giữ nguyên thứ tự knowledge trả về
    entries.sort(key=lambda entry: -blended[entry[0].disease_id])
    return prediction, entries, blended, graph_ids
