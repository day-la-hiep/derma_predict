def get_specificity_weights(presentation_rows: list[dict[str, Any]], link_rows: list[dict[str, Any]],
                            ancestors: dict[str, list[str]]) -> dict[str, float]:
    """IDF = ln(P(d|v)/P(d)) khi prior đều: node có ở mọi bệnh thì 0, "sẩn phù" nặng hơn "ngứa"."""
    diseases_by_feature: dict[str, set[str]] = defaultdict(set)
    for row in presentation_rows:
        for component in row["components"]:
            diseases_by_feature[component["id"]].add(row["disease_id"])
    for row in link_rows:
        diseases_by_feature[row["id"]].add(row["disease_id"])
    # bệnh có "lòng bàn tay" cũng là có "bàn tay": đếm gộp để node cha không bao giờ nặng hơn node con
    for node_id, ids in list(diseases_by_feature.items()):
        for ancestor_id in ancestors.get(node_id, []):
            diseases_by_feature[ancestor_id] = diseases_by_feature.get(ancestor_id, set()) | ids
    disease_count = len({row["disease_id"] for row in [*presentation_rows, *link_rows]})
    return {node_id: math.log((disease_count + 1) / (len(ids) + 1)) for node_id, ids in diseases_by_feature.items()}

# ...
def build_candidate(disease_id: str, name: str, matches: list[GraphMatch], pattern: PresentationMatch | None,
                    ancestor_ids: list[str], weights: dict[str, float]) -> DiseaseCandidate | None:
    supporting = [match for match in matches if match.agrees and match.present]
    if not supporting:
        return None
    most_specific = max(supporting, key=lambda match: match.specificity)
    if most_specific.specificity < MIN_SPECIFICITY:
        return None
    # ...
    supported_ids = {match.graph_id or "" for match in supporting}
    # mâu thuẫn trừ đúng bằng IDF của node: dữ kiện đặc hiệu mà trái sách thì bằng chứng chống lại cũng mạnh
    contradicted_ids = {match.graph_id or "" for match in matches if not match.agrees} - supported_ids
    score = sum(weights.get(node_id, 1.0) for node_id in supported_ids) - sum(weights.get(node_id, 1.0) for node_id in contradicted_ids)
    return DiseaseCandidate(disease_id=disease_id, name=name, score=round(score, 3), matches=matches, evidence=evidence,
                            match=pattern, ancestor_ids=ancestor_ids)
