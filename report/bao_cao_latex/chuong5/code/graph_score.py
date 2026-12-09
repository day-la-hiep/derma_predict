def get_specificity_weights(pattern_rows: list[dict[str, Any]], path_rows: list[dict[str, Any]]) -> dict[str, float]:
    """IDF = ln(P(d|v)/P(d)) khi prior đều: node có ở mọi bệnh thì 0, "sẩn phù" nặng hơn "ngứa"."""
    diseases_by_value: dict[str, set[str]] = defaultdict(set)
    for row in pattern_rows:
        for component in row["components"]:
            diseases_by_value[component["id"]].add(row["disease_id"])
    for row in path_rows:
        diseases_by_value[row["id"]].add(row["disease_id"])
    disease_count = len({row["disease_id"] for row in [*pattern_rows, *path_rows]})
    return {node_id: math.log((disease_count + 1) / (len(ids) + 1)) for node_id, ids in diseases_by_value.items()}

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
    # mâu thuẫn trừ đúng bằng IDF của node: dữ kiện đặc hiệu mà trái sách thì bằng chứng chống lại cũng mạnh
    contradicted_ids = {match.graph_id or "" for match in matches if not match.agrees} - supported_ids
    score = sum(weights.get(node_id, 1.0) for node_id in supported_ids) - sum(weights.get(node_id, 1.0) for node_id in contradicted_ids)
    return DiseaseCandidate(disease_id=disease_id, name=name, score=round(score, 3), matches=matches, evidence=evidence,
                            match=pattern, ancestor_ids=ancestor_ids)

