async def gather(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]
    if not presentations:
        return {"core_prediction": None, "sources": [], "tool_calls": []}

    sources: list[SourceRecord] = []
    logs: list[ToolLog] = []

    # Pha 1: các nguồn chỉ cần dữ kiện người bệnh. Mỗi lần gọi có mã S# để E# và reflect trỏ về.
    prediction: CorePrediction | None = None
    for call, result, log in await run_planned_calls(plan_patient_calls(ctx, presentations), first_number=1):
        logs.append(log)
        if result is None:
            continue
        tool = call["tool"]
        if tool == "graph_match":
            prediction = result
        else:
            sources.append(SourceRecord(tool=tool, call=log.id, data=result))

    # Pha 2: nguồn cần ứng viên graph (truy vấn theo ứng viên và mở 1 bước quanh bệnh).
    candidates = prediction.candidates if prediction else []
    for call, result, log in await run_planned_calls(plan_candidate_calls(candidates), first_number=len(logs) + 1):
        # ...
        sources.append(record)
    # ...
    return {
        "core_prediction": prediction.model_dump(mode="json") if prediction else None,
        "sources": [source.model_dump(mode="json") for source in sources],
        "tool_calls": [log.model_dump(mode="json") for log in logs],
    }
