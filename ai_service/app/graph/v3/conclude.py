from typing import Any

from langchain_core.messages import SystemMessage
from langgraph.runtime import Runtime

from app.common.messages import get_dialogue_history
from app.context.agent_context import AgentContext
from app.prompt.v3.pre_diagnosis_prompts import ANSWER
from app.reasoning.structured_llm_calls import get_model_for_turn
from app.state.v3.diagnosis import EvidenceRow, Hypothesis
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.tools.v3.reason_cot import Reasoning
from app.tools.v3.write_report import build_turn_hypotheses
_URGENCY_TEXT = {"urgent": "KHẨN CẤP — cần đi khám / cấp cứu ngay", "soon": "nên đi khám sớm trong vài ngày", "routine": "có thể đặt lịch khám da liễu"}


async def reply(state: PreDiagnosisState, ctx: AgentContext, system: str) -> dict[str, Any]:
    ai = await get_model_for_turn(ctx).ainvoke([SystemMessage(content=system), *get_dialogue_history(state["messages"])])
    return {"messages": [ai]}


def describe_told(facts: list[Fact]) -> str:
    return "; ".join(f"{f.text} ({f.assertion})" for f in facts if f.source != "history")


def build_answer_context(state: PreDiagnosisState) -> str:
    facts = [Fact.model_validate(x) for x in state.get("facts", [])]
    urgency = state.get("urgency", "routine")
    lines = [f"Mức khẩn cấp: {_URGENCY_TEXT.get(urgency, urgency)}"]
    finish = state.get("finish_reason", "insufficient")
    reasons = {"sufficient": "Có bằng chứng để gợi ý hỗ trợ, vẫn cần bác sĩ xác nhận.",
               "insufficient": "Chưa đủ bằng chứng để xác định hướng gợi ý.",
               "conflict": "Nguồn bằng chứng mâu thuẫn, chưa thể kết luận.",
               "budget_exhausted": "Đã đạt giới hạn lượt hỏi, KHÔNG có nghĩa đã đủ chắc.",
               "reflection_failed": "Không hoàn tất đánh giá bằng chứng, chỉ đưa lời dặn an toàn.",
               "urgent": "Có dấu hiệu nguy hiểm, khuyên đi khám/cấp cứu ngay."}
    lines.append(f"Lý do kết thúc: {reasons.get(finish, reasons['insufficient'])}")
    lines += [f"Dấu hiệu nguy hiểm: {f}" for f in state.get("red_flags", [])]
    told = describe_told(facts)
    lines.append(f"Người bệnh đã kể: {told or '(chưa rõ)'}")
    if not state.get("ranking") and urgency != "urgent":
        lines.append("Chưa đủ thông tin để gợi ý: khuyên người bệnh đến bác sĩ da liễu khám trực tiếp.")
    return "\n".join(lines)


async def finalize(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    reflection = Reasoning.model_validate(state.get("reflection", {}))
    hypotheses = [Hypothesis.model_validate(item) for item in state.get("hypotheses", [])]
    rows = [EvidenceRow.model_validate(item) for item in state.get("evidence", [])]
    runtime.context.turn_hypotheses = build_turn_hypotheses(reflection.per_disease, hypotheses, rows)
    return await reply(state, runtime.context, ANSWER.format(context=build_answer_context(state)))
