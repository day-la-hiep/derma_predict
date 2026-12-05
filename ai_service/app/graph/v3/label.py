import re
from typing import Any

from derma_shared.core_prediction import (
    CorePrediction, DiseaseCandidate, GraphDiseaseProfile, PatientPresentation, PresentationRole,
)
from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.graph.v3.core_predict import image_source_ref
from app.graph.v3.gather import get_latest_message_id
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.evidence_pool import TIER, CallRef, Conflict, EvidenceItem, SourceRecord
from app.state.v3.facts import Fact
from app.state.v3.pre_diagnosis_state import CnnScore, PreDiagnosisState

CNN_CONFLICT_MIN = 0.6
TEXT_LIMIT = 500
_NON_WORD = re.compile(r"[^\w]+")
_OCR_FIX = str.maketrans({"ƣ": "ư", "Ƣ": "Ư"})


async def label(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    items = build_evidence(state)
    conflicts = find_conflicts(state, items, bool(runtime.context.image_keys))

    lines = [f"{item.id} [{TIER[item.source]}/{item.source}] {item.text[:80]}" for item in items]
    lines += [conflict.detail for conflict in conflicts]
    await emit_tool_step(runtime.context, "label", {"evidence": len(items), "conflicts": len(conflicts)}, "\n".join(lines))
    return {
        "evidence": [item.model_dump(mode="json") for item in items],
        "conflicts": [conflict.model_dump(mode="json") for conflict in conflicts],
    }


def squash(text: str) -> str:
    # So nguyên văn bỏ qua dấu câu, khoảng trắng và lỗi OCR "ƣ" của sách.
    fixed = text.translate(_OCR_FIX)
    words = _NON_WORD.sub(" ", fixed).split()
    return " ".join(words).lower()


def get_graph_evidence_key(candidate: DiseaseCandidate) -> str:
    return f"graph:{candidate.disease_id}"


# --- Kho bằng chứng E# ---

def build_evidence(state: PreDiagnosisState) -> list[EvidenceItem]:
    payload = state.get("core_prediction")
    prediction = CorePrediction.model_validate(payload) if payload else None
    graph_call = None
    for log in state.get("tool_calls", []):
        if log["tool"] == "graph_match":
            graph_call = log["id"]
            break

    items = build_graph_items(prediction, graph_call)
    graph_quotes = get_graph_quotes(prediction)
    book_items_by_chunk: dict[str, EvidenceItem] = {}
    conversation_message_ids = {message.id for message in state["messages"] if message.id}

    for payload in state.get("sources", []):
        record = SourceRecord.model_validate(payload)
        if record.tool == "graph_expand":
            items.extend(build_expand_items(record.data, prediction, record.call))
        elif record.tool == "hybrid_search":
            items.extend(add_book_items(record, graph_quotes, book_items_by_chunk))
        elif record.tool == "patient_context":
            text = describe_patient_history(record.data, conversation_message_ids)
            if text:
                items.append(EvidenceItem(source="patient_context", key="patient", calls=[CallRef(call=record.call)],
                                          title="Hồ sơ theo dõi của bệnh nhân (các lần trước)", text=text))

    items.extend(build_cnn_items(state.get("cnn_scores", [])))
    for number, item in enumerate(items, 1):
        item.id = f"E{number}"
    return items


def get_graph_quotes(prediction: CorePrediction | None) -> list[str]:
    # chunk sách chứa câu trích của graph (của ứng viên hoặc từng dữ kiện khớp) được đánh dấu graph_anchor
    if not prediction:
        return []
    quotes: list[str] = []
    for candidate in prediction.candidates:
        quotes.append(squash(candidate.evidence.quote))
        for item in candidate.matches:
            if item.evidence:
                quotes.append(squash(item.evidence.quote))
    return quotes


def build_graph_items(prediction: CorePrediction | None, call: str | None) -> list[EvidenceItem]:
    if not prediction:
        return []
    items: list[EvidenceItem] = []
    for candidate in prediction.candidates:
        evidence = candidate.evidence
        supporting: list[str] = []
        conflicting: list[str] = []
        for item in candidate.matches:
            line = f"{item.role}={item.text}→{item.path}:{item.graph_name}"
            if item.agrees and item.present:
                supporting.append(line)
            elif not item.agrees:
                conflicting.append(line)
        text = f"{candidate.name} — điểm {candidate.score}, khớp: {', '.join(supporting)}"
        if conflicting:
            text += f"; trái sách: {', '.join(conflicting)}"
        match = candidate.match
        if match:
            missing = f", thiếu {', '.join(match.missing)}" if match.missing else ""
            contextual = ", phụ thuộc ngữ cảnh" if match.contextual else ""
            text += f"; mẫu '{match.graph_presentation_name}' khớp {match.coverage}{missing}{contextual}"
        text += f". “{evidence.quote}”"
        items.append(EvidenceItem(
            source="graph_match", key=get_graph_evidence_key(candidate), title=evidence.title,
            pages=f"trang PDF {evidence.original_page}", text=text, calls=[CallRef(call=call)] if call else [],
        ))
    return items


def build_expand_items(data: list[dict[str, Any]], prediction: CorePrediction | None, call: str) -> list[EvidenceItem]:
    # Mẫu biểu hiện đã là ứng viên thì có E# riêng rồi.
    matched_presentation_ids: set[str] = set()
    if prediction:
        for candidate in prediction.candidates:
            if candidate.match:
                matched_presentation_ids.add(candidate.match.graph_presentation_id)

    items: list[EvidenceItem] = []
    for profile_payload in data:
        profile = GraphDiseaseProfile.model_validate(profile_payload)
        for presentation in profile.presentations:
            if presentation.presentation_id in matched_presentation_ids:
                continue
            components = ", ".join(f"{component.role}={component.name}" for component in presentation.components)
            contextual = "; phụ thuộc ngữ cảnh" if presentation.contextual else ""
            text = f"{profile.name} — mẫu khác '{presentation.name}': {components}{contextual}"
            title = ""
            pages = ""
            if presentation.evidence:
                quote = presentation.evidence[0]
                title = quote.title
                pages = f"trang PDF {quote.original_page}"
                text += f". “{quote.quote}”"
            items.append(EvidenceItem(source="graph_expand", key=f"graphx:{presentation.presentation_id}",
                                      title=title, pages=pages, text=text, calls=[CallRef(call=call)]))
    return items


def add_book_items(record: SourceRecord, graph_quotes: list[str], items_by_chunk: dict[str, EvidenceItem]) -> list[EvidenceItem]:
    """Chunk sách của một lần tra; chunk đã có E# (lần tra trước lấy ra) chỉ ghi thêm lần tra, không trả lại."""
    new_items: list[EvidenceItem] = []
    for rank, chunk in enumerate(record.data.get("chunks", []), 1):
        chunk_id = str(chunk.get("chunk_id"))
        ref = CallRef(call=record.call, rank=rank)
        if chunk_id in items_by_chunk:
            items_by_chunk[chunk_id].calls.append(ref)
            continue
        text = str(chunk.get("text", ""))
        squashed = squash(text)
        is_graph_anchor = any(quote and quote in squashed for quote in graph_quotes)
        item = EvidenceItem(
            source="hybrid_search", key=chunk_id, title=str(chunk.get("title", "")), pages=str(chunk.get("pages", "")),
            text=f"[{chunk.get('section', '')}] {text[:TEXT_LIMIT]}", calls=[ref], graph_anchor=is_graph_anchor,
        )
        items_by_chunk[chunk_id] = item
        new_items.append(item)
    return new_items


def build_cnn_items(scores: list[CnnScore]) -> list[EvidenceItem]:
    scores_by_image: dict[int, list[CnnScore]] = {}
    for score in scores:
        scores_by_image.setdefault(score.get("image_index", 1), []).append(score)

    items: list[EvidenceItem] = []
    for image_index in sorted(scores_by_image):
        labels = ", ".join(f"{score['label']} {score['prob']:.0%}" for score in scores_by_image[image_index])
        items.append(EvidenceItem(source="cnn", key=f"cnn:{image_index}", title=f"CNN ảnh {image_index}", text=labels))
    return items


def describe_patient_history(data: dict[str, Any], current: set[str]) -> str:
    """Graph theo dõi → một dòng cho reflect; bỏ dữ kiện của chính hội thoại này (đã có trong nhóm tổn thương)."""
    old_facts = [fact for fact in data.get("facts", []) if fact.get("source_message_id") not in current]

    parts: list[str] = []
    for lesion in data.get("lesions", []):
        site = lesion.get("site_text") or "chưa rõ vị trí"
        values: list[str] = []
        for fact in old_facts:
            if fact.get("lesion_id") != lesion["id"]:
                continue
            absent = " (không)" if fact.get("present") is False else ""
            values.append(f"{fact['role']}={fact['label']}{absent}")
        if values:
            parts.append(f"tổn thương [{site}]: {', '.join(values)}")

    long_term = []
    for fact in old_facts:
        if fact.get("fact_type") in ("medication", "allergy", "history"):
            long_term.append(f"{fact['fact_type']}: {fact['label']}")
    if long_term:
        parts.append("; ".join(long_term))

    if not parts:
        return ""
    return "Đã ghi ở các lần trước (không phải bằng chứng sách): " + " · ".join(parts)


# --- Mâu thuẫn ---

def find_conflicts(state: PreDiagnosisState, items: list[EvidenceItem], current_image: bool) -> list[Conflict]:
    payload = state.get("core_prediction")
    prediction = CorePrediction.model_validate(payload) if payload else None
    candidates = prediction.candidates if prediction else []
    evidence_id_by_key = {item.key: item.id for item in items}
    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]

    conflicts: list[Conflict] = []
    # CNN giữ qua các lượt, nhưng chỉ so với graph ở lượt có ảnh mới.
    if current_image:
        message_id = get_latest_message_id(state)
        conflicts += find_cnn_conflicts(items, state.get("cnn_scores", []), candidates, evidence_id_by_key, message_id)
    conflicts += find_image_text_conflicts(presentations, candidates, evidence_id_by_key)
    facts = [Fact.model_validate(f) for f in state.get("facts", [])]
    conflicts += find_color_corrections(facts)
    return conflicts


def find_cnn_conflicts(items: list[EvidenceItem], scores: list[CnnScore], candidates: list[DiseaseCandidate],
                       evidence_id_by_key: dict[str, str], message_id: str) -> list[Conflict]:
    conflicts: list[Conflict] = []
    for item in items:
        if item.source != "cnn":
            continue
        image_index = int(item.key.split(":")[1])
        top = None
        for score in scores:
            if score.get("image_index", 1) == image_index:
                top = score
                break
        if not top or not top["disease_id"] or top["prob"] < CNN_CONFLICT_MIN:
            continue

        image_ref = image_source_ref(message_id, image_index)
        same_image_candidates = []
        for candidate in candidates:
            if any(c.source == "image" and c.source_ref == image_ref and c.agrees for c in candidate.matches):
                same_image_candidates.append(candidate)
        # CNN thường ra nhóm (vd Bullous): ứng viên là bệnh con của nhóm đó thì không mâu thuẫn
        graph_ids: set[str] = set()
        for candidate in same_image_candidates:
            graph_ids |= {candidate.disease_id, *candidate.ancestor_ids}
        if top["disease_id"] in graph_ids:
            continue

        refs = [item.id]
        for candidate in same_image_candidates:
            refs.append(evidence_id_by_key[get_graph_evidence_key(candidate)])
        conflicts.append(Conflict(
            kind="cnn_graph", refs=refs,
            detail=f"CNN ảnh {image_index} xếp đầu {top['label']} {top['prob']:.0%} ({top['disease_id']}) nhưng graph không ra bệnh này cho ảnh đó",
        ))
    return conflicts


def find_image_text_conflicts(presentations: list[PatientPresentation], candidates: list[DiseaseCandidate],
                              evidence_id_by_key: dict[str, str]) -> list[Conflict]:
    image_groups = [p for p in presentations if any(c.source == "image" for c in p.components)]
    text_groups = [p for p in presentations if all(c.source == "text" for c in p.components)]
    # Một nhóm lời kể và một ảnh trong lượt: coi là cùng tổn thương, so node giá trị graph đã chuẩn hoá theo vai trò.
    if len(text_groups) != 1 or len(image_groups) != 1:
        return []

    graph_values: dict[tuple[str, PresentationRole], set[str]] = {}
    # E# của ứng viên đã khớp từng giá trị graph, để mâu thuẫn trỏ được về bằng chứng hai phía.
    cited: dict[tuple[str, PresentationRole], set[str]] = {}
    for candidate in candidates:
        evidence_id = evidence_id_by_key[get_graph_evidence_key(candidate)]
        for component in candidate.matches:
            if not component.agrees or not component.present:
                continue
            key = (component.source, component.role)
            if component.graph_id:  # Knowledge luôn điền graph_id cho thành phần đã khớp; kiểm để kiểu không còn None
                graph_values.setdefault(key, set()).add(component.graph_id)
            cited.setdefault(key, set()).add(evidence_id)

    conflicts: list[Conflict] = []
    for (source, role), text_values in graph_values.items():
        if source != "text":
            continue
        image_values = graph_values.get(("image", role))
        if not image_values or text_values & image_values:
            continue
        refs = sorted(cited[(source, role)] | cited[("image", role)], key=lambda evidence_id: int(evidence_id[1:]))
        conflicts.append(Conflict(
            kind="image_text", presentation_id=text_groups[0].presentation_id, role=role, refs=refs,
            detail=f"{role}: lời kể {sorted(text_values)} khác ảnh {sorted(image_values)}",
        ))
    return conflicts


def find_color_corrections(facts: list[Fact]) -> list[Conflict]:
    colors_by_group: dict[str, list[Fact]] = {}
    for fact in facts:
        if fact.slot == "color" and fact.source == "text" and fact.assertion == "present" and fact.presentation_id:
            colors_by_group.setdefault(fact.presentation_id, []).append(fact)

    conflicts: list[Conflict] = []
    for presentation_id, color_facts in colors_by_group.items():
        color_texts = {fact.text.lower() for fact in color_facts}
        messages = {fact.source_ref for fact in color_facts}
        if len(color_texts) > 1 and len(messages) > 1:
            conflicts.append(Conflict(kind="self_correction", presentation_id=presentation_id, role="COLOR",
                                      detail=f"Các tin khác nhau cho màu khác nhau: {sorted(color_texts)}"))
    return conflicts
