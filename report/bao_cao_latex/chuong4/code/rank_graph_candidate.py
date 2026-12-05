def rank_candidate(candidate: DiseaseCandidate) -> tuple[int, bool, int, str, str]:
    match = candidate.match
    unique_matches = {(component.role, component.graph_id) for component in match.matched}
    # số dữ kiện khớp trước: mẫu một thành phần ("ngứa") khớp trọn không được đẩy bệnh khớp nhiều dữ kiện ra khỏi top 3
    matched_count = len(unique_matches)
    is_partial_match = match.coverage != "complete"
    return -matched_count, is_partial_match, len(match.contradicted), candidate.disease_id, match.evidence.id
