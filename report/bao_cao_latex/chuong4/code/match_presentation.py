def match_graph_presentation(
    patient_presentation_id: str, resolved: list[tuple[PatientComponent, str | None]], row: dict[str, Any], evidence: BookEvidence,
) -> PresentationMatch | None:
    pattern_components = {(part["role"], part["id"]) for part in row["components"]}
    # Mỗi lần so khớp dùng một dẫn chứng để tránh ghép đặc điểm từ nhiều đoạn sách.
    supported_components = {
        (part["role"], part["id"])
        for part in row["components"]
        if evidence.id in part["evidence_ids"]
    }

    matched_facts: set[tuple[str, str | None]] = set()
    contradicted_facts: set[tuple[str, str | None]] = set()
    for component, node_id in resolved:
        fact = (component.role, node_id)
        if not component.present and fact in pattern_components:
            contradicted_facts.add(fact)
        if component.present and fact in supported_components:
            matched_facts.add(fact)

    matched_facts -= contradicted_facts
    has_lesion_or_symptom = any(role in _ANCHORS for role, _ in matched_facts)
    if not has_lesion_or_symptom:
        return None

    # Các vị trí trong cùng mẫu có thể thay thế nhau.
    has_expected_site = any(role == "SITE" for role, _ in pattern_components)
    has_matched_site = any(role == "SITE" for role, _ in matched_facts)
    if has_matched_site:
        contradicted_facts = {fact for fact in contradicted_facts if fact[0] != "SITE"}

    missing_facts = pattern_components - matched_facts - contradicted_facts
    missing_site = has_expected_site and not has_matched_site
    missing_other_facts = any(role != "SITE" for role, _ in missing_facts)
    complete = not (row["contextual"] or missing_site or missing_other_facts or contradicted_facts)
    # ...
