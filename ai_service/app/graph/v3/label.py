import re
from typing import Any

from derma_shared.core_prediction import CorePrediction, GraphDiseaseProfile, PatientPresentation, PresentationRole
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.graph.v3.core_predict import image_source_ref
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.evidence_pool import TIER, CallRef, Conflict, EvidenceItem, SourceRecord
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import CnnScore, PreDiagnosisState

CNN_CONFLICT_MIN = 0.6
TEXT_LIMIT = 500
_NON_WORD = re.compile(r"[^\w]+")
_OCR_FIX = str.maketrans({"ƣ": "ư", "Ƣ": "Ư"})


def squash(text: str) -> str:
    # So nguyên văn bỏ qua dấu câu, khoảng trắng và lỗi OCR "ƣ" của sách.
    return " ".join(_NON_WORD.sub(" ", text.translate(_OCR_FIX)).split()).lower()


def build_graph_items(prediction: CorePrediction | None, call: str | None) -> list[EvidenceItem]:
    items: list[EvidenceItem] = []
    for c in prediction.candidates if prediction else []:
        m, e = c.match, c.match.evidence
        matched = ", ".join(f"{f.role}={f.text}" for f in m.matched)
        missing = f"; thiếu: {', '.join(m.missing)}" if m.missing else ""
        context = "; phụ thuộc ngữ cảnh" if m.contextual else ""
        items.append(EvidenceItem(
            source="graph_match", key=f"graph:{c.disease_id}:{e.id}", title=e.title, pages=f"trang PDF {e.original_page}",
            text=f"{c.name} — mẫu '{m.graph_presentation_name}', khớp {m.coverage}: {matched}{missing}{context}. “{e.quote}”",
            calls=[CallRef(call=call)] if call else [],
        ))
    return items


def build_expand_items(data: list[dict[str, Any]], prediction: CorePrediction | None, call: str) -> list[EvidenceItem]:
    used = {c.match.graph_presentation_id for c in prediction.candidates} if prediction else set[str]()
    items: list[EvidenceItem] = []
    for profile in (GraphDiseaseProfile.model_validate(d) for d in data):
        for p in profile.presentations:
            if p.presentation_id in used:
                continue
            parts = ", ".join(f"{c.role}={c.name}" for c in p.components)
            quote = p.evidence[0] if p.evidence else None
            items.append(EvidenceItem(
                source="graph_expand", key=f"graphx:{p.presentation_id}", title=quote.title if quote else "",
                pages=f"trang PDF {quote.original_page}" if quote else "",
                text=f"{profile.name} — mẫu khác '{p.name}': {parts}{'; phụ thuộc ngữ cảnh' if p.contextual else ''}"
                     + (f". “{quote.quote}”" if quote else ""),
                calls=[CallRef(call=call)],
            ))
    return items


def build_cnn_items(scores: list[CnnScore]) -> list[EvidenceItem]:
    by_image: dict[int, list[CnnScore]] = {}
    for s in scores:
        by_image.setdefault(s.get("image_index", 1), []).append(s)
    return [
        EvidenceItem(
            source="cnn", key=f"cnn:{index}", title=f"CNN ảnh {index}",
            text=", ".join(f"{s['label']} {s['prob']:.0%}" for s in items),
        )
        for index, items in sorted(by_image.items())
    ]


def describe_patient_history(data: dict[str, Any], current: set[str]) -> str:
    """Graph theo dõi → một dòng cho reflect; bỏ dữ kiện của chính hội thoại này (đã có trong nhóm tổn thương)."""
    facts = [f for f in data.get("facts", []) if f.get("source_message_id") not in current]
    sites = {les["id"]: les.get("site_text") or "chưa rõ vị trí" for les in data.get("lesions", [])}
    parts: list[str] = []
    for lesion_id, site in sites.items():
        values = [f"{f['role']}={f['label']}{' (không)' if f.get('present') is False else ''}" for f in facts if f.get("lesion_id") == lesion_id]
        if values:
            parts.append(f"tổn thương [{site}]: {', '.join(values)}")
    long_term = [f"{f['fact_type']}: {f['label']}" for f in facts if f.get("fact_type") in ("medication", "allergy", "history")]
    if long_term:
        parts.append("; ".join(long_term))
    return "Đã ghi ở các lần trước (không phải bằng chứng sách): " + " · ".join(parts) if parts else ""


def build_evidence(state: PreDiagnosisState) -> list[EvidenceItem]:
    payload = state.get("core_prediction")
    prediction = CorePrediction.model_validate(payload) if payload else None
    graph_call = next((log["id"] for log in state.get("tool_calls", []) if log["tool"] == "graph_match"), None)
    items = build_graph_items(prediction, graph_call)
    quotes = [squash(c.match.evidence.quote) for c in prediction.candidates] if prediction else []
    by_key: dict[str, EvidenceItem] = {}
    for record in (SourceRecord.model_validate(s) for s in state.get("sources", [])):
        if record.tool == "graph_expand":
            items.extend(build_expand_items(record.data, prediction, record.call))
        elif record.tool == "hybrid_search":
            for rank, chunk in enumerate(record.data.get("chunks", []), 1):
                key = str(chunk.get("chunk_id"))
                ref = CallRef(call=record.call, rank=rank)
                if key in by_key:
                    # Cùng chunk do nhiều lần tra lấy ra: một E#, ghi thêm lần tra.
                    by_key[key].calls.append(ref)
                    continue
                text = str(chunk.get("text", ""))
                by_key[key] = EvidenceItem(
                    source="hybrid_search", key=key, title=str(chunk.get("title", "")), pages=str(chunk.get("pages", "")),
                    text=f"[{chunk.get('section', '')}] {text[:TEXT_LIMIT]}", calls=[ref],
                    graph_anchor=any(q and q in squash(text) for q in quotes),
                )
                items.append(by_key[key])
        elif record.tool == "similar_cases":
            for rank, case in enumerate(record.data.get("cases", []), 1):
                facts = "; ".join(str(f.get("label", f)) if isinstance(f, dict) else str(f) for f in case.get("symptoms_and_facts") or [])  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
                items.append(EvidenceItem(
                    source="similar_cases", key=f"case:{case.get('case_id')}", title="Ca bệnh đã được bác sĩ kết luận",
                    text=f"Kết luận: {case.get('diagnosis')}. Dữ kiện: {facts[:300]}. Nhận định: {str(case.get('doctor_assessment') or '')[:200]}",
                    calls=[CallRef(call=record.call, rank=rank)],
                ))
        elif record.tool == "patient_context":
            text = describe_patient_history(record.data, {m.id for m in state["messages"] if m.id})
            if text:
                items.append(EvidenceItem(source="patient_context", key="patient", calls=[CallRef(call=record.call)],
                                          title="Hồ sơ theo dõi của bệnh nhân (các lần trước)", text=text))
    items.extend(build_cnn_items(state.get("cnn_scores", [])))
    for i, item in enumerate(items, 1):
        item.id = f"E{i}"
    return items


def find_conflicts(state: PreDiagnosisState, items: list[EvidenceItem], current_image: bool) -> list[Conflict]:
    payload = state.get("core_prediction")
    prediction = CorePrediction.model_validate(payload) if payload else None
    candidates = prediction.candidates if prediction else []
    latest = next((m for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), None)
    message_id = (latest.id or "") if latest else ""
    graph_ids = {i.key: i.id for i in items}
    conflicts: list[Conflict] = []

    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]
    image_groups = [p for p in presentations if any(o.source == "image" for o in p.components)]
    # CNN giữ qua các lượt, nhưng chỉ so với graph ở lượt có ảnh mới.
    for item in (i for i in items if i.source == "cnn" and current_image):
        index = int(item.key.split(":")[1])
        top = next((s for s in state.get("cnn_scores", []) if s.get("image_index", 1) == index), None)
        if not top or not top["disease_id"] or top["prob"] < CNN_CONFLICT_MIN:
            continue
        ref = image_source_ref(message_id, index)
        same_image = [c for c in candidates if any(f.source == "image" and f.source_ref == ref for f in c.match.matched)]
        if top["disease_id"] not in {c.disease_id for c in same_image}:
            conflicts.append(Conflict(
                kind="cnn_graph", refs=[item.id, *(graph_ids[f"graph:{c.disease_id}:{c.match.evidence.id}"] for c in same_image)],
                detail=f"CNN ảnh {index} xếp đầu {top['label']} {top['prob']:.0%} ({top['disease_id']}) nhưng graph không ra bệnh này cho ảnh đó",
            ))

    text_groups = [p for p in presentations if all(o.source == "text" for o in p.components)]
    if len(text_groups) == 1 and len(image_groups) == 1:
        # Một nhóm lời kể và một ảnh trong lượt: coi là cùng tổn thương, so node giá trị graph đã chuẩn hoá theo vai trò.
        graph_values: dict[tuple[str, PresentationRole], set[str]] = {}
        # E# của ứng viên đã khớp từng giá trị graph, để mâu thuẫn trỏ được về bằng chứng hai phía.
        cited: dict[tuple[str, PresentationRole], set[str]] = {}
        for c in candidates:
            for f in c.match.matched:
                if f.graph_id:  # Knowledge luôn điền graph_id cho thành phần đã khớp; kiểm để kiểu không còn None
                    graph_values.setdefault((f.source, f.role), set()).add(f.graph_id)
                cited.setdefault((f.source, f.role), set()).add(graph_ids[f"graph:{c.disease_id}:{c.match.evidence.id}"])
        for (source, role), ids in graph_values.items():
            other = graph_values.get(("image", role)) if source == "text" else None
            if other and not ids & other:
                conflicts.append(Conflict(
                    kind="image_text", presentation_id=text_groups[0].presentation_id, role=role,
                    refs=sorted(cited[(source, role)] | cited[("image", role)], key=lambda i: int(i[1:])),
                    detail=f"{role}: lời kể {sorted(ids)} khác ảnh {sorted(other)}",
                ))

    facts = [Fact.model_validate(f) for f in state.get("facts", [])]
    colors: dict[str, list[Fact]] = {}
    for f in facts:
        if f.slot == "color" and f.source == "text" and f.assertion == "present" and f.presentation_id:
            colors.setdefault(f.presentation_id, []).append(f)
    for pid, group in colors.items():
        texts = {f.text.lower() for f in group}
        sources = {f.source_ref for f in group}
        if len(texts) > 1 and len(sources) > 1:
            conflicts.append(Conflict(kind="self_correction", presentation_id=pid, role="COLOR",
                                      detail=f"Các tin khác nhau cho màu khác nhau: {sorted(texts)}"))
    return conflicts


async def label(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    items = build_evidence(state)
    conflicts = find_conflicts(state, items, bool(runtime.context.image_keys))
    await emit_tool_step(runtime.context, "label", {"evidence": len(items), "conflicts": len(conflicts)},
                         "\n".join([*(f"{i.id} [{TIER[i.source]}/{i.source}] {i.text[:80]}" for i in items), *(c.detail for c in conflicts)]))
    return {"evidence": [i.model_dump(mode="json") for i in items], "conflicts": [c.model_dump(mode="json") for c in conflicts]}
