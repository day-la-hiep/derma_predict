from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph  # pyright: ignore[reportMissingTypeStubs]

from app.context.agent_context import AgentContext
from app.graph.v3.check import safety, route_after_safety
from app.graph.v3.conclude import finalize
from app.graph.v3.deliberate import reflect_core, route_after_reflect, run_calls
from app.graph.v3.gather import gather, route_after_gather
from app.graph.v3.intake import intake
from app.graph.v3.label import label
from app.state.v3.pre_diagnosis_state import PreDiagnosisState


def build_pre_diagnosis_graph(
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> CompiledStateGraph[Any, AgentContext, Any, Any]:
    graph = StateGraph(PreDiagnosisState, context_schema=AgentContext)
    graph.add_node("intake", intake)
    graph.add_node("safety", safety)
    graph.add_node("gather", gather)
    graph.add_node("label", label)
    graph.add_node("reflect", reflect_core)
    graph.add_node("tools", run_calls)
    graph.add_node("answer", finalize)
    graph.add_edge(START, "intake")
    graph.add_edge("intake", "safety")
    graph.add_conditional_edges("safety", route_after_safety, ["answer", "gather"])
    graph.add_conditional_edges("gather", route_after_gather, ["answer", "label"])
    graph.add_edge("label", "reflect")
    graph.add_conditional_edges("reflect", route_after_reflect, ["tools", "answer"])
    graph.add_edge("tools", "label")
    graph.add_edge("answer", END)
    return graph.compile(checkpointer=checkpointer, name="pre_diagnosis")
