def check_reflection(result: Reflection, state: PreDiagnosisState, items: list[EvidenceItem], askable: dict[str, list[str]]) -> tuple[dict[str, Any], list[str]]:
    # ...
    evidence_ids = {item.id for item in items}

    ranking = check_ranking(result.ranking, candidate_ids, evidence_ids, notes)
    reply_notes = keep_known_cites(result.reply_notes, evidence_ids)
    if reply_notes != result.reply_notes.strip():
        notes.append("bỏ mã E# không tồn tại trong reply_notes")
    # ...
    if result.next == "retrieve":
        # Mọi lần gọi trong lượt (cả gather lẫn tools): reflect không được tra lại câu gather đã tra.
        done_keys = [get_call_key(log["tool"], log["input"]) for log in state.get("tool_calls", [])]
        new_calls = [call for call in result.tool_calls[:3] if get_call_key(call.tool, call.model_dump()) not in done_keys]
        if new_calls and rounds < MAX_ROUNDS:
            reflection["tool_calls"] = [call.model_dump(mode="json") for call in new_calls]
            return update | {"decision": "retrieve_more", "rounds": rounds + 1, "question": {}}, notes
    # ...
    ask = result.question
    if result.next in ("ask", "retrieve") and ask:
        if ask.role in askable.get(ask.presentation_id, []):
            question = build_question(ask, state, notes)
            asked = [*state.get("asked", []), f"{ask.presentation_id}:{ask.role}"]
            return update | {"decision": "ask", "question": question, "asked": asked}, notes
    # ...
