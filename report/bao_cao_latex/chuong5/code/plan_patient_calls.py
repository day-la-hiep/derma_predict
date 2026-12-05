def plan_patient_calls(ctx: AgentContext, presentations: list[PatientPresentation]) -> list[PlannedCall]:
    graph_input = CorePredictionInput(presentations=presentations)
    calls: list[PlannedCall] = [{
        "tool": "graph_match",
        "purpose": "so khớp graph",
        # ...
        "job": get_knowledge_client().match_core_presentations(graph_input),
    }]
    for presentation in presentations:
        query, entities = build_presentation_query(presentation)
        calls.append({
            "tool": "hybrid_search",
            "purpose": f"nhóm {presentation.presentation_id}",
            # ...
            "job": search_book(query, entities),
        })
    # ...
    return calls
