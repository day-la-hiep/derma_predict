def plan_patient_calls(ctx: AgentContext, presentations: list[PatientPresentation]) -> list[PlannedCall]:
    graph_input = CorePredictionInput(presentations=presentations)
    calls: list[PlannedCall] = [{
        "tool": "graph_match",
        "purpose": "so khớp graph",
        "args": {"presentations": [p.presentation_id for p in presentations]},
        "job": get_knowledge_client().match_core_presentations(graph_input),
    }]
    for presentation in presentations:
        query, entities = build_presentation_query(presentation)
        calls.append({
            "tool": "hybrid_search",
            "purpose": f"nhóm {presentation.presentation_id}",
            "args": {"query": query, "entities": [entity.model_dump() for entity in entities]},
            "job": search_book(query, entities),
        })
    if ctx.patient_profile_id:
        calls.append({
            "tool": "patient_context",
            "purpose": "hồ sơ bệnh nhân",
            "args": {"patient_profile_id": ctx.patient_profile_id},
            "job": get_patient_context(ctx),
        })
    return calls
