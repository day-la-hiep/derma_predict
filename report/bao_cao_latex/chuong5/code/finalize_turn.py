async def finalize(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    if state.get("urgency") == "urgent":
        ctx.turn_hypotheses = []
        out = await reply(state, ctx, ANSWER.format(context=build_urgent_context(state)))
        # câu miễn trừ do code gắn, không phó mặc cho LLM
        text = out["messages"][0].text.replace(DISCLAIMER, "").strip()
        return {"messages": [AIMessage(content=f"{text}\n\n{DISCLAIMER}")]}

    question = state.get("question") or {}
    if state.get("decision") == "ask" and question.get("text"):
        ask = " ".join(part for part in (question.get("reason"), question.get("text")) if part)
        prompt = "\n\n".join(part for part in (question.get("ack"), ask, ASK_HINT) if part)
        return {"messages": [AIMessage(content=prompt)]}
    return {"messages": [AIMessage(content=render_conclusion(state, ctx))]}
