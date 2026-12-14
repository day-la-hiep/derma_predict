# tính trọng số IDF cho từng node: càng ít bệnh có thì trọng số càng cao
def get_specificity_weights(presentation_rows: list[dict[str, Any]], link_rows: list[dict[str, Any]],
                            ancestors: dict[str, list[str]]) -> dict[str, float]:
    # gom các bệnh nối tới từng node, qua biểu hiện tổn thương hoặc nối thẳng
    diseases_by_feature: dict[str, set[str]] = defaultdict(set)
    for row in presentation_rows:
        for component in row["components"]:
            diseases_by_feature[component["id"]].add(row["disease_id"])
    for row in link_rows:
        diseases_by_feature[row["id"]].add(row["disease_id"])
    # node cha tính cả bệnh của node con
    for node_id, ids in list(diseases_by_feature.items()):
        for ancestor_id in ancestors.get(node_id, []):
            diseases_by_feature[ancestor_id] = diseases_by_feature.get(ancestor_id, set()) | ids
    disease_count = len({row["disease_id"] for row in [*presentation_rows, *link_rows]})
    return {node_id: math.log((disease_count + 1) / (len(ids) + 1)) for node_id, ids in diseases_by_feature.items()}

# ...
# chấm điểm một bệnh từ các dữ kiện khớp, trả None nếu bệnh không đủ điều kiện gợi ý
def build_candidate(disease_id: str, name: str, matches: list[GraphMatch], pattern: PresentationMatch | None,
                    ancestor_ids: list[str], weights: dict[str, float]) -> DiseaseCandidate | None:
    # phải có ít nhất một dữ kiện người bệnh có và sách cũng ghi có
    supporting = [match for match in matches if match.agrees and match.present]
    if not supporting:
        return None
    # chỉ khớp các dữ kiện phổ biến thì chưa đủ để gợi ý bệnh
    most_specific = max(supporting, key=lambda match: match.specificity)
    if most_specific.specificity < MIN_SPECIFICITY:
        return None
    # ...
    supported_ids = {match.graph_id or "" for match in supporting}
    # dữ kiện trái sách bị trừ đúng bằng trọng số của node
    contradicted_ids = {match.graph_id or "" for match in matches if not match.agrees} - supported_ids
    score = sum(weights.get(node_id, 1.0) for node_id in supported_ids) - sum(weights.get(node_id, 1.0) for node_id in contradicted_ids)
    return DiseaseCandidate(disease_id=disease_id, name=name, score=round(score, 3), matches=matches, evidence=evidence,
                            match=pattern, ancestor_ids=ancestor_ids)
