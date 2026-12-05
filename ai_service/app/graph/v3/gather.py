import asyncio
from typing import Any, Literal, TypedDict

from derma_shared.core_prediction import (
    CorePrediction, CorePredictionInput, DiseaseCandidate, PatientComponent, PatientPresentation,
)
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.deps import get_knowledge_client
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.evidence_pool import SourceRecord, SourceTool, ToolLog
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.tools.hybrid_retrieval.kg import ExtractedEntity
from app.tools.v3.core_sources import call_logged, expand_diseases, get_patient_context, search_book


MAX_QUESTION_SEARCHES = 2


class PlannedCall(TypedDict):
    tool: Literal["graph_match"] | SourceTool
    purpose: str
    args: dict[str, Any]
    job: Any


async def gather(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]
    findings = [PatientComponent.model_validate(f) for f in state.get("findings", [])]
    questions = state.get("questions", [])
    if not presentations and not findings and not questions:
        # rỗng chứ không None: None là graph_match lỗi, câu trả lời sẽ báo "chưa tra được kho" thay vì xin mô tả thêm
        return {"core_prediction": CorePrediction(candidates=[]).model_dump(mode="json"), "sources": [], "tool_calls": []}

    sources: list[SourceRecord] = []
    logs: list[ToolLog] = []

    # Pha 1: các nguồn chỉ cần dữ kiện người bệnh. Mỗi lần gọi có mã S# để E# và reflect trỏ về.
    # Chỉ có câu hỏi thì không so khớp graph: kết quả rỗng chứ không None (None là graph_match lỗi).
    prediction = None if presentations or findings else CorePrediction(candidates=[])
    for call, result, log in await run_planned_calls(plan_patient_calls(ctx, presentations, findings, questions), first_number=1):
        logs.append(log)
        if result is None:
            continue
        tool = call["tool"]
        if tool == "graph_match":
            prediction = result
        else:
            sources.append(SourceRecord(tool=tool, call=log.id, data=result))

    # Pha 2: nguồn cần ứng viên graph (truy vấn theo ứng viên và mở 1 bước quanh bệnh).
    candidates = prediction.candidates if prediction else []
    for call, result, log in await run_planned_calls(plan_candidate_calls(candidates), first_number=len(logs) + 1):
        logs.append(log)
        if result is None:
            continue
        # pha 2 chỉ có graph_expand và hybrid_search
        if call["tool"] == "graph_expand":
            record = SourceRecord(tool="graph_expand", call=log.id, data=[profile.model_dump(mode="json") for profile in result])
        else:
            record = SourceRecord(tool="hybrid_search", call=log.id, data=result)
        sources.append(record)

    await report_gather(ctx, logs, len(presentations), len(candidates))
    return {
        "core_prediction": prediction.model_dump(mode="json") if prediction else None,
        "sources": [source.model_dump(mode="json") for source in sources],
        "tool_calls": [log.model_dump(mode="json") for log in logs],
    }


def plan_patient_calls(ctx: AgentContext, presentations: list[PatientPresentation],
                       findings: list[PatientComponent], questions: list[str]) -> list[PlannedCall]:
    calls: list[PlannedCall] = []
    if presentations or findings:
        graph_input = CorePredictionInput(presentations=presentations, findings=findings)
        calls.append({
            "tool": "graph_match",
            "purpose": "so khớp graph",
            "args": {"presentations": [p.presentation_id for p in presentations], "findings": [f.text for f in findings]},
            "job": get_knowledge_client().match_core_presentations(graph_input),
        })
    searches = [(f"nhóm {p.presentation_id}", p.components) for p in presentations]
    if findings:
        searches.append(("dữ kiện ngoài tổn thương", findings))
    for purpose, components in searches:
        query, entities = build_component_query(components)
        if not query:
            continue
        calls.append({
            "tool": "hybrid_search",
            "purpose": purpose,
            "args": {"query": query, "entities": [entity.model_dump() for entity in entities]},
            "job": search_book(query, entities),
        })
    # tra theo nguyên câu hỏi; thực thể để trống, reflect điền khi cần tra thêm
    for question in questions[:MAX_QUESTION_SEARCHES]:
        calls.append({
            "tool": "hybrid_search",
            "purpose": f"câu hỏi: {question}",
            "args": {"query": question, "entities": []},
            "job": search_book(question, []),
        })
    if ctx.patient_profile_id:
        calls.append({
            "tool": "patient_context",
            "purpose": "hồ sơ bệnh nhân",
            "args": {"patient_profile_id": ctx.patient_profile_id},
            "job": get_patient_context(ctx),
        })
    return calls


def plan_candidate_calls(candidates: list[DiseaseCandidate]) -> list[PlannedCall]:
    calls: list[PlannedCall] = []
    for candidate in candidates:
        query, entities = build_candidate_query(candidate)
        calls.append({
            "tool": "hybrid_search",
            "purpose": f"ứng viên {candidate.name} ({candidate.disease_id})",
            "args": {"query": query, "entities": [entity.model_dump() for entity in entities]},
            "job": search_book(query, entities),
        })
    if candidates:
        disease_ids: list[str] = []
        for candidate in candidates:
            if candidate.disease_id not in disease_ids:
                disease_ids.append(candidate.disease_id)
        calls.append({
            "tool": "graph_expand",
            "purpose": "mở rộng graph quanh ứng viên",
            "args": {"disease_ids": disease_ids},
            "job": expand_diseases(disease_ids),
        })
    return calls


async def run_planned_calls(calls: list[PlannedCall], first_number: int) -> list[tuple[PlannedCall, Any, ToolLog]]:
    logged_jobs = []
    for number, call in enumerate(calls, first_number):
        logged_jobs.append(call_logged(f"S{number}", "gather", 0, call["tool"], call["purpose"], call["args"], call["job"]))
    results = await asyncio.gather(*logged_jobs)

    outcomes: list[tuple[PlannedCall, Any, ToolLog]] = []
    for call, (result, log) in zip(calls, results, strict=True):
        outcomes.append((call, result, log))
    return outcomes


async def report_gather(ctx: AgentContext, logs: list[ToolLog], presentation_count: int, candidate_count: int) -> None:
    lines: list[str] = []
    for log in logs:
        status = "lỗi " + log.error if log.error else "ok"
        lines.append(f"{log.tool}: {status} ({log.ms} ms)")
    await emit_tool_step(ctx, "gather", {"presentations": presentation_count, "candidates": candidate_count}, "\n".join(lines))


def build_component_query(components: list[PatientComponent]) -> tuple[str, list[ExtractedEntity]]:
    vietnamese_words: list[str] = []
    english_words: list[str] = []
    entities: list[ExtractedEntity] = []
    for component in components:
        if not component.present:
            continue
        if component.text not in vietnamese_words:
            vietnamese_words.append(component.text)
        if component.text_en and component.text_en not in english_words:
            english_words.append(component.text_en)
        entities.append(ExtractedEntity(text=component.text_en or component.text, vi=component.text, type="symptom"))

    vietnamese = " ".join(vietnamese_words)
    english = " ".join(english_words)
    query = f"{vietnamese} / {english}" if english else vietnamese
    return query, entities


def build_candidate_query(candidate: DiseaseCandidate) -> tuple[str, list[ExtractedEntity]]:
    matched_texts: list[str] = []
    entities = [ExtractedEntity(text=candidate.name, vi=candidate.name, type="disease")]
    for component in candidate.matches:
        # một dữ kiện khớp bệnh qua nhiều đường đi chỉ đưa vào truy vấn một lần
        if not component.agrees or not component.present or component.text in matched_texts:
            continue
        matched_texts.append(component.text)
        entities.append(ExtractedEntity(text=component.text_en or component.text, vi=component.text, type="symptom"))
    return " ".join([candidate.name, *matched_texts]), entities


def get_latest_message_id(state: PreDiagnosisState) -> str:
    for message in reversed(state["messages"]):
        if isinstance(message, HumanMessage):
            return message.id or ""
    return ""
