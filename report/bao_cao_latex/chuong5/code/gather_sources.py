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
        logs.append(log)
        if result is None:
            continue
        # pha 2 chỉ có graph_expand và hybrid_search
        if call["tool"] == "graph_expand":
            record = SourceRecord(tool="graph_expand", call=log.id, data=[profile.model_dump(mode="json") for profile in result])
        else:
            record = SourceRecord(tool="hybrid_search", call=log.id, data=result)
        sources.append(record)
