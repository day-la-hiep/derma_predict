async def run_calls(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    reflection = state.get("reflection") or {}
    calls = [CallSpec.model_validate(c) for c in reflection.get("tool_calls", [])]
    round_ = state.get("rounds", 0)
    previous_logs = state.get("tool_calls", [])

    jobs: list[tuple[CallSpec, Any]] = []
    for call in calls:
        if call.tool == "hybrid_search":
            jobs.append((call, search_book(call.query, call.entities)))
        elif call.disease_ids:
            jobs.append((call, expand_diseases(call.disease_ids)))
        else:
            logger.warning("tools: bỏ lời gọi %s vì thiếu disease_ids", call.tool)

    logged_jobs = []
    for number, (call, coro) in enumerate(jobs, len(previous_logs) + 1):
        logged_jobs.append(call_logged(f"S{number}", "tools", round_, call.tool, f"reflect vòng {round_}",
                                       call.model_dump(mode="json"), coro))
    results = await asyncio.gather(*logged_jobs)
    # ...
    all_logs = [*previous_logs, *(log.model_dump(mode="json") for log in logs)]
    return {"sources": sources, "tool_calls": all_logs}
