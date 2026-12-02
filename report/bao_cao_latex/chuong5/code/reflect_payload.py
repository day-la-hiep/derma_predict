async def reflect_core(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    # ...
    context = build_reflect_context(state, items, askable)
    system = SystemMessage(content=REFLECT_SYSTEM.replace("{context}", context))
    messages = [system, *get_dialogue_history(state["messages"])]
    try:
        result = await invoke_structured_with_retry(ctx, Reflection, messages, temperature=0)
    # ...
