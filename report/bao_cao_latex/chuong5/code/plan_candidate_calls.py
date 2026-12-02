def plan_candidate_calls(candidates: list[DiseaseCandidate]) -> list[PlannedCall]:
    calls: list[PlannedCall] = []
    for candidate in candidates:
        query, entities = build_candidate_query(candidate)
        calls.append({
            "tool": "hybrid_search",
            "purpose": f"ứng viên {candidate.name} ({candidate.disease_id})",
            "args": {"query": query, "entities": [entity.model_dump() for entity in entities]},
            "job": search_book(query, entities),
        })
    if candidates:
        disease_ids: list[str] = []
        for candidate in candidates:
            if candidate.disease_id not in disease_ids:
                disease_ids.append(candidate.disease_id)
        calls.append({
            "tool": "graph_expand",
            "purpose": "mở rộng graph quanh ứng viên",
            "args": {"disease_ids": disease_ids},
            "job": expand_diseases(disease_ids),
        })
    return calls
