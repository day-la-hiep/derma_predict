import asyncio
from typing import Any, Literal

from derma_shared.core_prediction import CorePrediction, CorePredictionInput, DiseaseCandidate, PatientPresentation
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.deps import get_knowledge_client
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.evidence_pool import SourceRecord, SourceTool, ToolLog
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.tools.hybrid_retrieval.kg import ExtractedEntity
from app.tools.v3.core_sources import call_logged, expand_diseases, get_patient_context, search_book, search_cases
from app.tools.v3.red_flag_rules import check_red_flags


def build_presentation_query(presentation: PatientPresentation) -> tuple[str, list[ExtractedEntity]]:
    present = [o for o in presentation.components if o.present]
    vi = " ".join(dict.fromkeys(o.text for o in present))
    en = " ".join(dict.fromkeys(o.text_en for o in present if o.text_en))
    entities = [ExtractedEntity(text=o.text_en or o.text, vi=o.text, type="symptom") for o in present]
    return f"{vi} / {en}" if en else vi, entities


def build_candidate_query(candidate: DiseaseCandidate) -> tuple[str, list[ExtractedEntity]]:
    matched = list(dict.fromkeys(f.text for f in candidate.match.matched))
    entities = [ExtractedEntity(text=candidate.name, vi=candidate.name, type="disease"),
                *(ExtractedEntity(text=f.text_en or f.text, vi=f.text, type="symptom") for f in candidate.match.matched)]
    return " ".join([candidate.name, *matched]), entities


def get_latest_message_id(state: PreDiagnosisState) -> str:
    latest = next((m for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), None)
    return (latest.id or "") if latest else ""


async def gather(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]
    sources: list[SourceRecord] = []
    logs: list[ToolLog] = []
    if not presentations:
        return {"core_prediction": None, "sources": [], "tool_calls": []}

    # Pha 1: các nguồn chỉ cần dữ kiện người bệnh. Mỗi lần gọi có mã S# để E# và reflect trỏ về.
    book_queries = [(p.presentation_id, *build_presentation_query(p)) for p in presentations]
    case_query = " ; ".join(q for _, q, _ in book_queries)
    case_entities = [e for _, _, ents in book_queries for e in ents]
    graph_input = CorePredictionInput(presentations=presentations)
    phase1: list[tuple[Literal["graph_match"] | SourceTool, str, dict[str, Any], Any]] = [
        ("graph_match", "so khớp graph", {"presentations": [p.presentation_id for p in presentations]},
         get_knowledge_client().match_core_presentations(graph_input)),
        *(("hybrid_search", f"nhóm {pid}", {"query": q, "entities": [e.model_dump() for e in ents]}, search_book(q, ents))
          for pid, q, ents in book_queries),
        ("similar_cases", "ca tương tự", {"query": case_query}, search_cases(case_query, case_entities)),
    ]
    if ctx.patient_profile_id:
        phase1.append(("patient_context", "hồ sơ bệnh nhân", {"patient_profile_id": ctx.patient_profile_id}, get_patient_context(ctx)))
    results = await asyncio.gather(*(call_logged(f"S{i}", "gather", 0, tool, why, args, coro)
                                     for i, (tool, why, args, coro) in enumerate(phase1, 1)))

    prediction: CorePrediction | None = None
    for (tool, *_), (result, log) in zip(phase1, results, strict=True):
        logs.append(log)
        if result is None:
            continue
        if tool == "graph_match":
            prediction = result
        else:
            sources.append(SourceRecord(tool=tool, call=log.id, data=result))

    # Pha 2: nguồn cần ứng viên graph (truy vấn theo ứng viên và mở 1 bước quanh bệnh).
    candidates = prediction.candidates if prediction else []
    phase2: list[tuple[SourceTool, str, dict[str, Any], Any]] = [
        ("hybrid_search", f"ứng viên {c.name} ({c.disease_id})", {"query": q, "entities": [e.model_dump() for e in ents]}, search_book(q, ents))
        for c in candidates for q, ents in [build_candidate_query(c)]
    ]
    if candidates and prediction:
        ids = list(dict.fromkeys(c.disease_id for c in candidates))
        phase2.append(("graph_expand", "mở rộng graph quanh ứng viên", {"disease_ids": ids}, expand_diseases(ids)))
    results2 = await asyncio.gather(*(call_logged(f"S{len(logs) + i}", "gather", 0, tool, why, args, coro)
                                      for i, (tool, why, args, coro) in enumerate(phase2, 1)))
    for (tool, *_), (result, log) in zip(phase2, results2, strict=True):
        logs.append(log)
        if result is not None:
            data = [r.model_dump(mode="json") for r in result] if tool == "graph_expand" else result
            sources.append(SourceRecord(tool=tool, call=log.id, data=data))

    await emit_tool_step(ctx, "gather", {"presentations": len(presentations), "candidates": len(candidates)},
                         "\n".join(f"{log.tool}: {'lỗi ' + log.error if log.error else 'ok'} ({log.ms} ms)" for log in logs))
    out: dict[str, Any] = {
        "core_prediction": prediction.model_dump(mode="json") if prediction else None,
        "sources": [s.model_dump(mode="json") for s in sources],
        "tool_calls": [log.model_dump(mode="json") for log in logs],
    }
    flags = check_red_flags([], candidates)
    if flags:
        out |= {"decision": "finalize", "finish_reason": "urgent", "urgency": "urgent", "question": {},
                "red_flags": [*state.get("red_flags", []), *(f"{f['name']}: {f['reason']}" for f in flags)]}
    return out


def route_after_gather(state: PreDiagnosisState) -> str:
    return "answer" if state.get("urgency") == "urgent" else "label"
