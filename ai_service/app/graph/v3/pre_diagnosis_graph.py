from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph  # pyright: ignore[reportMissingTypeStubs]

from app.context.agent_context import AgentContext
from app.graph.v3.ask import ask
from app.graph.v3.check import safety, route_after_safety
from app.graph.v3.conclude import finalize
from app.graph.v3.evidence import build_evidence
from app.graph.v3.hypothesis import hypothesize
from app.graph.v3.intake import intake
from app.graph.v3.retrieval import retrieve, retrieve_more
from app.graph.v3.revise import revise
from app.graph.v3.reflect import reflect, route_after_reflect
from app.state.v3.pre_diagnosis_state import PreDiagnosisState


def build_pre_diagnosis_graph(
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> CompiledStateGraph[Any, AgentContext, Any, Any]:
    graph = StateGraph(PreDiagnosisState, context_schema=AgentContext)
    graph.add_node("intake", intake)
    graph.add_node("hypothesize", hypothesize)
    graph.add_node("retrieve", retrieve)
    graph.add_node("build_evidence", build_evidence)
    graph.add_node("safety", safety)
    graph.add_node("reflect", reflect)
    graph.add_node("retrieve_more", retrieve_more)
    graph.add_node("revise", revise)
    graph.add_node("ask", ask)
    # Tên `answer` để chat graph stream token như v2 (`_STREAM_NODES`).
    graph.add_node("answer", finalize)
    graph.add_edge(START, "intake")
    graph.add_edge("intake", "safety")
    graph.add_conditional_edges("safety", route_after_safety, ["answer", "hypothesize"])
    graph.add_edge("hypothesize", "retrieve")
    graph.add_edge("retrieve", "build_evidence")
    graph.add_edge("build_evidence", "reflect")
    graph.add_conditional_edges("reflect", route_after_reflect, ["ask", "retrieve_more", "revise", "answer"])
    graph.add_edge("retrieve_more", "build_evidence")
    # sửa danh sách giả thuyết rồi tra sách cho bệnh mới (retrieve bỏ qua cặp bệnh, fact đã tra)
    graph.add_edge("revise", "retrieve")
    graph.add_edge("ask", END)
    graph.add_edge("answer", END)
    return graph.compile(checkpointer=checkpointer, name="pre_diagnosis")
