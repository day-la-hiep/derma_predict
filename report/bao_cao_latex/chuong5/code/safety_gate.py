def route_after_safety(state: PreDiagnosisState) -> str:
    if state.get("urgency") == "urgent":
        return "answer"
    return "gather"
