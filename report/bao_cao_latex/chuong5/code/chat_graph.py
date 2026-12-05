def route_after_triage(state: ChatState) -> str:
    if state.get("route") == "answer":
        return END
    return "pre_diagnosis"

# ...

def build_chat_graph(
    checkpointer: BaseCheckpointSaver[str] | None = None,
    *,
    pre_diagnosis: CompiledStateGraph[Any, AgentContext, Any, Any]
    | None = None,
    version: str | None = None,
) -> CompiledStateGraph[Any, AgentContext, Any, Any]:
    version = version or settings.AGENT_PRE_DIAGNOSIS_VERSION
    build, diag_keys = get_pre_diagnosis(version)
    graph = StateGraph(ChatState, context_schema=AgentContext)
    graph.add_node(
        "pre_diagnosis",
        build_pre_diagnosis_node(pre_diagnosis or build(), diag_keys, version),
    )
    if settings.AGENT_TRIAGE_ENABLED:
        graph.add_node("triage", triage)
        graph.add_edge(START, "triage")
        graph.add_conditional_edges(
            "triage", route_after_triage, ["pre_diagnosis", END]
        )
    else:
        graph.add_edge(START, "pre_diagnosis")
    graph.add_edge("pre_diagnosis", END)
    return graph.compile(
        # Bản RAM dùng cho test/debug và lúc import; worker thay bằng Postgres khi khởi động (`agent/persistence.py`).
        checkpointer=checkpointer or InMemorySaver(),
    )
