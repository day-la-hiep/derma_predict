async def finalize(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    question = state.get("question") or {}
    if state.get("decision") == "ask" and question.get("text"):
        ask = " ".join(part for part in (question.get("reason"), question.get("text")) if part)
        prompt = "\n\n".join(part for part in (question.get("ack"), ask, ASK_HINT) if part)
        return {"messages": [AIMessage(content=prompt)]}
    return {"messages": [AIMessage(content=render_conclusion(state, ctx))]}
