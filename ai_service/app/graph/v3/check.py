from typing import Any

from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.tools.v3.red_flag_rules import check_red_flags, get_urgency


async def safety(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    facts = [Fact.model_validate(x) for x in state.get("facts", [])]
    flags = check_red_flags(facts, [], state.get("recent_drugs", []))
    urgency = get_urgency(flags)
    result: dict[str, Any] = {"urgency": urgency, "red_flags": [f"{flag['name']}: {flag['reason']}" for flag in flags]}
    if urgency == "urgent":
        result |= {"decision": "finalize", "finish_reason": "urgent", "ranking": [], "claims": [], "reflection": {}, "question": {}}
        await emit_tool_step(runtime.context, "safety", {"urgency": urgency}, "Có dấu hiệu nguy hiểm: trả lời khẩn, không chờ retrieval hoặc reflect.")
    return result


def route_after_safety(state: PreDiagnosisState) -> str:
    return "answer" if state.get("urgency") == "urgent" else "hypothesize"
