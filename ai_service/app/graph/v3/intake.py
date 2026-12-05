import asyncio
import logging
from datetime import date, datetime
from typing import Any

from derma_shared.core_prediction import ResolveValuesInput, ValueQuery
from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.runtime import Runtime

from app.common.messages import message_text
from app.config.settings import settings
from app.context.agent_context import AgentContext
from app.deps import get_knowledge_client
from app.graph.v3.core_predict import FINDING_ROLES, SLOT_ROLES, build_findings, build_presentations, image_source_ref
from app.graph.v3.gather import get_latest_message_id
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.facts import Fact, merge_facts
from app.state.v3.pre_diagnosis_state import CnnScore, PreDiagnosisState, QuestionCandidate
from app.tools.v3.extract_slots import Slot, TextSlots, extract_slots
from app.tools.v3.image_analysis import classify_images, describe_image
from app.tools.v3.load_history import load_history

logger = logging.getLogger(__name__)

# presentation_id của fact người bệnh kể tiếp về tổn thương trong hồ sơ: phần sau là id PtPresentation.
_PROFILE_LESION = "lesion:"
# shortcut: ngưỡng cố định theo ngày, chưa xét loại bệnh (mạn tính kéo dài hơn); cần thì đặt ngưỡng theo bệnh trong graph.
_SAME_EPISODE_DAYS = 14  # trùng ngưỡng stale của knowledge: trong khoảng này là cùng đợt
_OLD_EPISODE_DAYS = 90  # quá ngưỡng không cho nối tổn thương cũ nữa
_GROUPED_SLOTS = ("color", "configuration", "location", "distribution", "symptom", "scale")
# Slot của bước trích → vai trò trên graph theo dõi (vai trò graph core, cộng các loại ngoài graph). Vảy chưa có vai trò graph: lưu như tổn thương thứ phát.
_GRAPH_ROLE = {**SLOT_ROLES, "scale": "LESION", "drug": "DRUG", "disease": "HISTORY", "duration": "COURSE"}
_ATTACHMENT_MARKER = "\n\n[Ảnh đính kèm]\n"


async def intake(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    messages = state["messages"]
    image_keys = ctx.image_keys
    first_turn = "facts_upto" not in state
    known_facts = [Fact.model_validate(item) for item in state.get("facts", [])]

    new_messages, patient_texts = read_new_messages(state, image_keys)

    # Hồ sơ nạp trước bước trích (chỉ lượt đầu) để tổn thương của lần tư vấn trước có số [N#] cho người bệnh kể tiếp.
    patient_record: dict[str, Any] = {}
    if first_turn:
        patient_record = await run_or_default("history", load_patient_record(ctx.patient_profile_id), {})
        lesions = describe_lesions(patient_record.get("lesions", []), patient_record.get("facts", []))
    else:
        lesions = state.get("patient_presentations", [])
    known_lines, known_groups = render_known_groups(known_facts, lesions)

    question: QuestionCandidate = state.get("question") or {}
    # chỉ khi lượt trước thật sự hỏi (decision ask); finalize cũng lưu `question` nhưng không gửi cho người bệnh.
    # Dùng câu người bệnh thấy: `topic` (dấu hiệu gốc) có thể khác câu LLM đã diễn đạt.
    asked_text = question.get("text", "") if state.get("decision") == "ask" else ""
    labeled_question = label_question(asked_text, question, known_groups)

    text_result, image_slots, image_issues, cnn_scores = await extract_signals(
        ctx, patient_texts, known_lines, labeled_question, image_keys,
    )
    slots = dedupe_slots([*text_result.items, *image_slots])
    for slot in slots:
        if slot.evolves_from and slot.existing_group:
            # model hay ghi cả hai dù prompt cấm; evolves_from cụ thể hơn (trạng thái mới của N), giữ nó để không gộp về node cũ
            slot.existing_group = None
            slot.presentation_key = slot.presentation_key or slot.evolves_from

    message_ids = [message.id or "" for message in new_messages]
    new_facts = build_facts(slots, message_ids, image_keys)
    link_groups(slots, new_facts, known_groups)
    share_onset(new_facts)
    evolving_groups = spread_evolution(new_facts)
    if asked_text and new_messages:
        attach_answer(slots, new_facts, known_facts, question, new_messages[-1].id, evolving_groups)

    await run_or_default("resolve_values", resolve_graph_values(new_facts), None)
    history_facts = load_history([*patient_record.get("facts", []), *patient_record.get("unmapped", [])])
    # lịch sử trước để lời kể của lượt này (source text) đè lên khi trùng khoá
    merged_facts = merge_facts(merge_facts(history_facts, known_facts), new_facts)

    if new_facts or cnn_scores or image_issues:
        await report_intake(ctx, new_facts, cnn_scores, image_issues, len(image_keys))

    latest_message_id = get_latest_message_id(state)
    conversation_facts = [fact for fact in merged_facts if fact.source != "history"]
    presentations = build_presentations(conversation_facts, latest_message_id, image_keys)
    findings = build_findings(merged_facts)

    # State của graph con mới mỗi lượt (chỉ `DIAG_KEYS` được nạp lại) nên không cần reset các key theo lượt.
    update: dict[str, Any] = {
        "facts": [fact.model_dump(mode="json") for fact in merged_facts],
        "facts_upto": len(messages),
        "presentations": [presentation.model_dump(mode="json") for presentation in presentations],
        "findings": [finding.model_dump(mode="json") for finding in findings],
        # Ảnh chỉ gửi ở một lượt; tín hiệu CNN giữ tới khi có ảnh mới.
        "cnn_scores": cnn_scores or state.get("cnn_scores", []),
        "pending_link": {},
        "questions": text_result.questions,
    }
    if first_turn:
        update["patient_presentations"] = lesions

    ctx.turn_images = build_turn_images(image_keys, cnn_scores, ctx.image_model)

    # Graph theo dõi nhận fact mới của lượt (turn.py ghi cuối lượt); fact ảnh mang origin=image.
    text_facts = [fact for fact in new_facts if fact.source == "text"]
    facts_to_save = text_facts + attach_image_groups(new_facts, merged_facts, latest_message_id)

    previous_link = state.get("pending_link") or {}
    asked_about_link = state.get("decision") == "ask" and question.get("presentation_id") == previous_link.get("presentation_id")
    if previous_link and asked_about_link:
        facts_to_save += resolve_pending_link(previous_link["fact_group"], text_facts, known_facts)

    new_link = find_pending_link(facts_to_save, lesions, image_keys, latest_message_id)
    if new_link:
        update["pending_link"] = new_link
        held_facts = [fact for fact in facts_to_save if fact.presentation_id == new_link["fact_group"]]
        facts_to_save = [fact for fact in facts_to_save if fact.presentation_id != new_link["fact_group"]]
        ctx.pending_link_facts = [to_graph_fact(fact, merged_facts, ctx.patient_profile_id, lesions)
                                  for fact in held_facts if fact.slot in _GRAPH_ROLE]
    ctx.turn_facts = [to_graph_fact(fact, merged_facts, ctx.patient_profile_id, lesions)
                      for fact in facts_to_save if fact.slot in _GRAPH_ROLE]
    return update


# --- Đọc lượt mới ---

def read_new_messages(state: PreDiagnosisState, image_keys: list[str]) -> tuple[list[AnyMessage], list[str]]:
    messages = state["messages"]
    start = state.get("facts_upto", 0)
    if start > len(messages):
        logger.warning("facts_upto=%d lớn hơn số tin nhắn %d, trích lại từ đầu", start, len(messages))
        start = 0

    new_messages: list[AnyMessage] = []
    patient_texts: list[str] = []
    for message in messages[start:]:
        if not isinstance(message, HumanMessage):
            continue
        text = message_text(message)
        if not text.strip():
            continue
        if image_keys:
            # Tên file và khoá lưu trữ do turn gắn vào, không phải lời mô tả của người bệnh.
            text = text.partition(_ATTACHMENT_MARKER)[0]
            if not text.strip():
                continue
        new_messages.append(message)
        patient_texts.append(text)
    return new_messages, patient_texts


async def load_patient_record(patient_id: str) -> dict[str, Any]:
    if not patient_id:
        return {}
    return await get_knowledge_client().get_patient_facts(patient_id)


async def run_or_default(name: str, coro: Any, default: Any) -> Any:
    # Một nhánh của khối 0 lỗi (VLM, CNN, LLM) thì bỏ nhánh đó, các nhánh còn lại vẫn cho dữ kiện.
    try:
        return await coro
    except Exception as exc:  # noqa: BLE001
        logger.warning("intake: nhánh %s lỗi: %s", name, exc)
        return default


async def extract_signals(
    ctx: AgentContext, patient_texts: list[str], known_lines: list[str], question: str, image_keys: list[str],
) -> tuple[TextSlots, list[Slot], list[str], list[CnnScore]]:
    # Ba nhánh song song: trích chữ ‖ mô tả ảnh ‖ CNN.
    text_task = run_or_default("extract_slots", extract_slots(ctx, patient_texts, known_lines, question), TextSlots(questions=[]))
    image_task = describe_images(image_keys)
    if image_keys:
        cnn_task = run_or_default("cnn", classify_images(image_keys, per_image=True, model_id=ctx.image_model), [])
    else:
        cnn_task = asyncio.sleep(0, [])  # không có ảnh: trả [] ngay để gather vẫn đủ 3 nhánh
    text_slots, (image_slots, image_issues), cnn_scores = await asyncio.gather(text_task, image_task, cnn_task)
    return text_slots, image_slots, image_issues, cnn_scores


async def describe_images(image_keys: list[str]) -> tuple[list[Slot], list[str]]:
    tasks = []
    for index, key in enumerate(image_keys, 1):
        tasks.append(run_or_default("vision", describe_image(key, index), ([], None)))
    results = await asyncio.gather(*tasks)

    slots: list[Slot] = []
    issues: list[str] = []
    for index, (image_slots, issue) in enumerate(results, 1):
        slots.extend(image_slots)
        if issue:
            issues.append(f"ảnh {index}: {issue}")
    return slots, issues


# --- Tổn thương đã biết ---

def describe_lesions(lesions: list[dict[str, Any]], graph_facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gắn tóm tắt dấu hiệu hiện hành và ngày ghi nhận gần nhất vào từng tổn thương cũ để đưa vào bước trích."""
    described: list[dict[str, Any]] = []
    for lesion in lesions:
        labels: list[str] = []
        last_confirmed = ""
        morphology_ids: set[str] = set()
        for fact in graph_facts:
            if fact.get("lesion_id") != lesion.get("id") or fact.get("present") is False:
                continue
            label = fact.get("label")
            if label and label not in labels:
                labels.append(label)
            last_confirmed = max(last_confirmed, fact.get("last_confirmed_at") or "")
            if fact.get("role") == "LESION" and fact.get("graph_id"):
                morphology_ids.add(fact["graph_id"])

        summary = " · ".join(labels) or lesion.get("site_text", "")
        described.append({**lesion, "summary": summary, "last_confirmed": last_confirmed,
                          "lesion_graph_ids": sorted(morphology_ids)})
    return described


def get_lesion_age_days(lesion: dict[str, Any], today: date | None = None) -> int | None:
    last_confirmed = lesion.get("last_confirmed") or ""
    if len(last_confirmed) < 10:
        return None
    today = today or datetime.now().astimezone().date()
    return (today - date.fromisoformat(last_confirmed[:10])).days


def render_known_groups(known: list[Fact], lesions: list[dict[str, Any]] | None = None,
                        today: date | None = None) -> tuple[list[str], list[str]]:
    """Fact đã biết theo tổn thương [N#] (hội thoại này, rồi hồ sơ) để bước trích chỉ được tổn thương cũ; trả kèm presentation_id theo thứ tự N."""
    told_facts = [fact for fact in known if fact.source != "history"]

    groups: list[str] = []
    for fact in told_facts:
        if fact.presentation_id and fact.presentation_id not in groups:
            groups.append(fact.presentation_id)

    lines: list[str] = []
    for number, group in enumerate(groups, 1):
        items: list[str] = []
        for fact in told_facts:
            if fact.presentation_id != group:
                continue
            assertion = "" if fact.assertion == "present" else f" ({fact.assertion})"
            items.append(f"{fact.slot}: {fact.text}{assertion}")
        lines.append(f"[N{number}] " + ", ".join(items))

    for lesion in lesions or []:
        age = get_lesion_age_days(lesion, today)
        if not lesion.get("summary"):
            continue
        # quá lâu thì luôn là tổn thương mới: không cho LLM chọn (LLM bỏ qua ngày khi tự so)
        if age is not None and age > _OLD_EPISODE_DAYS:
            continue
        groups.append(_PROFILE_LESION + lesion["id"])
        tag = "hồ sơ, đợt cũ" if age is not None and age > _SAME_EPISODE_DAYS else "hồ sơ"
        when = f", {age} ngày trước" if age is not None else ""
        lines.append(f"[N{len(groups)}] ({tag}{when}) {lesion['summary']}")

    for fact in told_facts:
        if not fact.presentation_id:
            lines.append(f"{fact.slot}: {fact.text} ({fact.assertion})")
    return lines, groups


def label_question(asked_text: str, question: QuestionCandidate, groups: list[str]) -> str:
    # câu hỏi kèm số [N#] để câu trả lời mô tả thêm tổn thương đó dùng existing_group, không tạo nhóm mới
    target = question.get("presentation_id")
    if not asked_text or target not in groups:
        return asked_text
    return f"{asked_text} (về tổn thương [N{groups.index(target) + 1}])"


# --- Slot → Fact ---

def dedupe_slots(slots: list[Slot]) -> list[Slot]:
    """Model đôi khi ghi một chi tiết hai lần (một bản kèm onset): giữ một bản, ưu tiên bản có onset."""
    kept: dict[tuple[object, ...], Slot] = {}
    for slot in slots:
        key = (slot.source, slot.ref, slot.slot, slot.text.strip().lower(), slot.assertion,
               slot.presentation_key, slot.existing_group, slot.evolves_from)
        if key not in kept:
            kept[key] = slot
        elif slot.onset and not kept[key].onset:
            kept[key] = slot
    return list(kept.values())


def build_facts(slots: list[Slot], message_ids: list[str], image_keys: list[str]) -> list[Fact]:
    facts: list[Fact] = []
    for index, slot in enumerate(slots):
        refs = message_ids if slot.source == "text" else image_keys
        source_ref = refs[slot.ref - 1] if 1 <= slot.ref <= len(refs) else ""

        presentation_id = None
        if source_ref:
            if slot.source == "image":
                # Giữ các ảnh độc lập ngay cả khi MedGemma chưa gán nhóm cho một chi tiết.
                presentation_id = f"image:{source_ref}:{slot.presentation_key or 0}"
            elif slot.presentation_key:
                presentation_id = f"{source_ref}:{slot.presentation_key}"
            elif slot.slot == "morphology":
                presentation_id = f"{source_ref}:lesion:{index}"

        facts.append(Fact(
            slot=slot.slot, text=slot.text.strip(), text_en=slot.text_en.strip(), source=slot.source,
            assertion=slot.assertion, source_ref=source_ref, presentation_id=presentation_id, onset=slot.onset,
        ))
    return facts


def link_groups(slots: list[Slot], facts: list[Fact], known_groups: list[str]) -> None:
    """Đổi số [N#] model trả về (existing_group / evolves_from) thành presentation_id thật."""
    for slot, fact in zip(slots, facts, strict=True):
        if slot.evolves_from and not slot.existing_group and fact.presentation_id:
            if slot.evolves_from <= len(known_groups):
                fact.evolves_from = known_groups[slot.evolves_from - 1]
            else:
                logger.warning("intake: evolves_from N%d ngoài phạm vi %d nhóm, bỏ liên kết diễn tiến",
                               slot.evolves_from, len(known_groups))

        if slot.existing_group:
            if slot.existing_group <= len(known_groups):
                fact.presentation_id = known_groups[slot.existing_group - 1]
            else:
                # model bịa số nhóm không có (hay gặp khi danh sách rỗng): coi là tổn thương mới, các slot cùng số vẫn đi chung
                logger.warning("intake: existing_group N%d ngoài phạm vi %d nhóm, coi là tổn thương mới",
                               slot.existing_group, len(known_groups))
                fact.presentation_id = f"{fact.source_ref}:new{slot.existing_group}" if fact.source_ref else None


def share_onset(facts: list[Fact]) -> None:
    # thời gian kể riêng ("từ tối qua" thành slot duration không nhóm): tin chỉ có một tổn thương mới thì đó là lúc tổn thương đó bắt đầu
    loose_onsets = []
    lesion_groups: set[str] = set()
    for fact in facts:
        if fact.source != "text":
            continue
        if fact.slot == "duration" and fact.onset and not fact.presentation_id:
            loose_onsets.append(fact.onset)
        if fact.slot in ("morphology", "scale") and fact.presentation_id:
            lesion_groups.add(fact.presentation_id)

    if len(loose_onsets) != 1 or len(lesion_groups) != 1:
        return
    for fact in facts:
        if fact.presentation_id in lesion_groups and fact.slot in ("morphology", "scale") and not fact.onset:
            fact.onset = loose_onsets[0]


def spread_evolution(facts: list[Fact]) -> dict[str, str]:
    """Cả nhóm diễn tiến cùng trỏ về tổn thương cũ, kể cả chi tiết model quên ghi evolves_from; trả map nhóm → nhóm cũ."""
    evolving_groups: dict[str, str] = {}
    for fact in facts:
        if fact.evolves_from and fact.presentation_id:
            evolving_groups[fact.presentation_id] = fact.evolves_from

    for fact in facts:
        if fact.presentation_id in evolving_groups and not fact.evolves_from:
            fact.evolves_from = evolving_groups[fact.presentation_id]
    return evolving_groups


def attach_answer(
    slots: list[Slot], facts: list[Fact], known: list[Fact], question: QuestionCandidate,
    reply_id: str | None, evolving_groups: dict[str, str],
) -> None:
    """Nhóm trong câu trả lời không có hình thái riêng (vd "ngứa, đóng vảy vàng") đang tả tổn thương được hỏi."""
    target = question.get("presentation_id")
    if not target or not reply_id:
        return
    target_is_told = any(fact.presentation_id == target and fact.source == "text" for fact in known)
    if not target_is_told:
        return

    asked_slot = question.get("slot")
    answer_groups: set[str | None] = set()
    for slot, fact in zip(slots, facts, strict=True):
        if slot.answers_question and fact.slot == asked_slot:
            answer_groups.add(fact.presentation_id)
    groups_with_lesion: set[str | None] = set()
    for fact in facts:
        if fact.slot == "morphology" and fact.presentation_id:
            groups_with_lesion.add(fact.presentation_id)
    groups_with_lesion -= answer_groups

    for slot, fact in zip(slots, facts, strict=True):
        answers = slot.answers_question and fact.slot == asked_slot
        # đã chỉ rõ tổn thương cũ khác (existing_group) thì không kéo về tổn thương được hỏi
        is_loose = fact.presentation_id not in groups_with_lesion and fact.slot in _GROUPED_SLOTS and not slot.existing_group
        if not (answers or is_loose):
            continue
        if fact.source_ref != reply_id:
            continue
        # chi tiết của trạng thái mới (màu của vảy...) không bị kéo về tổn thương cũ dù trả lời đúng câu hỏi về nó
        if fact.presentation_id in evolving_groups:
            continue
        if fact.source == "text" and fact.assertion in ("present", "absent"):
            fact.presentation_id = target


async def resolve_graph_values(facts: list[Fact]) -> None:
    # Chuẩn hoá một lần theo bộ từ vựng graph core; so khớp graph và graph theo dõi dùng lại `graph_id`, không tra chữ lại.
    targets: list[Fact] = []
    for fact in facts:
        if fact.slot in FINDING_ROLES and fact.text and fact.assertion in ("present", "absent", "history"):
            targets.append(fact)
    if not targets:
        return

    queries = [ValueQuery(role=FINDING_ROLES[fact.slot], text=fact.text[:120], text_en=fact.text_en[:120]) for fact in targets]
    result = await get_knowledge_client().resolve_values(ResolveValuesInput(items=queries))
    for fact, resolved in zip(targets, result.items, strict=True):
        fact.graph_id = resolved.graph_id

    # "bề mặt nhẵn", "bờ rõ" hay bị trích vào hình thái nhưng trên graph là Descriptor không thuộc màu / phân bố
    unresolved = [fact for fact in targets if not fact.graph_id and FINDING_ROLES[fact.slot] == "LESION"]
    if not unresolved:
        return
    queries = [ValueQuery(role="FEATURE", text=fact.text[:120], text_en=fact.text_en[:120]) for fact in unresolved]
    result = await get_knowledge_client().resolve_values(ResolveValuesInput(items=queries))
    for fact, resolved in zip(unresolved, result.items, strict=True):
        fact.graph_id = resolved.graph_id


# --- Báo cáo bước intake ---

def render_facts(facts: list[Fact]) -> str:
    lines: list[str] = []
    for fact in facts:
        node = f" → {fact.graph_id}" if fact.graph_id else ""
        flag = f" [{fact.assertion}]" if fact.assertion != "present" else ""
        lines.append(f"- {fact.slot}: {fact.text}{node} · {fact.source}{flag}")
    return "\n".join(lines) or "(không có dữ kiện mới)"


async def report_intake(ctx: AgentContext, new_facts: list[Fact], cnn_scores: list[CnnScore],
                        image_issues: list[str], image_count: int) -> None:
    lines = [render_facts(new_facts)]
    top_labels = [f"{score['label']} {score['prob']:.0%}" for score in cnn_scores[:3]]
    if top_labels:
        lines.append("CNN: " + ", ".join(top_labels))
    lines.extend(image_issues)
    await emit_tool_step(ctx, "intake", {"new": len(new_facts), "images": image_count}, "\n".join(lines))


def build_turn_images(image_keys: list[str], cnn_scores: list[CnnScore], image_model: str | None) -> list[dict[str, Any]]:
    turn_images: list[dict[str, Any]] = []
    for index, key in enumerate(image_keys, 1):
        top_k = [{"label": score["label"], "score": score["prob"]} for score in cnn_scores if score.get("image_index") == index]
        if not top_k:
            continue
        turn_images.append({"storage_key": key, "model": image_model or settings.SKIN_CNN_DEFAULT_MODEL, "top_k": top_k})
    return turn_images


# --- Nối nhóm ảnh với tổn thương cũ ---

def find_pending_link(facts: list[Fact], lesions: list[dict[str, Any]], keys: list[str], reply_id: str) -> dict[str, Any] | None:
    """Nhóm chỉ có trong ảnh có vị trí (máy nhìn) trùng một tổn thương cũ: chưa nối, hỏi người bệnh trước."""
    for fact in facts:
        group = fact.presentation_id or ""
        if fact.source != "image" or fact.slot != "location" or not fact.graph_id or not group.startswith("image:"):
            continue
        matching_lesions = [lesion for lesion in lesions if fact.graph_id in get_site_ids(lesion)]
        image_key, _, group_number = group.removeprefix("image:").rpartition(":")
        if not matching_lesions or group_number == "0" or image_key not in keys:
            continue
        old_lesion = matching_lesions[0]
        # id nhóm theo `build_presentations` để reflect hỏi đúng nhóm
        presentation_id = f"{image_source_ref(reply_id, keys.index(image_key) + 1)}:{group_number}"
        return {"presentation_id": presentation_id, "fact_group": group, "lesion_id": old_lesion["id"],
                "site": old_lesion.get("site_text") or fact.text}
    return None


def resolve_pending_link(fact_group: str, text_new: list[Fact], known: list[Fact]) -> list[Fact]:
    """Lượt sau câu hỏi xác nhận: vị trí người bệnh vừa kể gắn vào nhóm ảnh (nối tổn thương cũ theo vị trí đó); không kể thì nhóm ảnh thành tổn thương mới."""
    for fact in text_new:
        if fact.slot == "location" and fact.graph_id:
            fact.presentation_id = fact_group  # cùng object trong `merged` nên get_lesion_id thấy vị trí này
    return [fact for fact in known if fact.presentation_id == fact_group and fact.source == "image" and fact.slot != "location"]


def attach_image_groups(new: list[Fact], merged: list[Fact], reply_id: str) -> list[Fact]:
    """Fact ảnh để ghi graph: một nhóm ảnh + một nhóm lời kể chưa có hình thái thì gộp, slot lời kể đã có thì theo lời kể."""
    image_facts = [fact for fact in new if fact.source == "image"]
    image_groups = {fact.presentation_id for fact in image_facts}
    text_groups = set()
    for fact in new:
        if fact.source == "text" and fact.presentation_id and fact.slot in _GROUPED_SLOTS:
            text_groups.add(fact.presentation_id)

    # hình thái chưa khớp graph ("vết") không tạo được tổn thương nên vẫn tính là nhóm chưa có hình thái
    groups_without_lesion = []
    for group in text_groups:
        has_lesion = any(f.presentation_id == group and f.slot == "morphology" and f.graph_id for f in merged)
        if not has_lesion:
            groups_without_lesion.append(group)

    target = None
    if len(groups_without_lesion) == 1 and len(image_groups) == 1:
        target = groups_without_lesion[0]

    told_slots: set[str] = set()
    if target:
        for fact in merged:
            if fact.presentation_id == target and fact.source == "text" and (fact.graph_id or fact.slot != "morphology"):
                told_slots.add(fact.slot)

    attached: list[Fact] = []
    for fact in image_facts:
        if target and fact.slot in told_slots:
            continue
        # source_ref của fact ảnh là khoá ảnh; graph cần id tin nhắn
        changes: dict[str, Any] = {"source_ref": reply_id}
        if target:
            changes["presentation_id"] = target
        attached.append(fact.model_copy(update=changes))
    return attached


# --- Fact → graph theo dõi ---

def get_site_ids(lesion: dict[str, Any]) -> list[str | None]:
    return lesion.get("site_related_graph_ids") or [lesion.get("site_graph_id")]


def get_lesion_id(fact: Fact, facts: list[Fact], patient_id: str, lesions: list[dict[str, Any]], today: date | None = None) -> str:
    group = fact.presentation_id
    if not group:
        return ""
    if group.startswith(_PROFILE_LESION):
        return group.removeprefix(_PROFILE_LESION)
    # Nhóm mới: id duy nhất toàn cục nên ghép id bệnh nhân với mã nhóm trong hội thoại.
    new_lesion_id = f"{patient_id}:{group}"

    group_facts = [f for f in facts if f.presentation_id == group]
    if any(f.evolves_from for f in group_facts):
        # trạng thái mới của tổn thương cũ: luôn là node riêng, nối EVOLVES_TO; không để khớp vị trí kéo về chính node cũ
        return new_lesion_id

    # chỉ vị trí người bệnh kể mới đủ chắc để nối tổn thương cũ; vị trí model ảnh nhìn ra phải hỏi lại (pending_link)
    told_site = None
    for f in group_facts:
        if f.slot == "location" and f.graph_id and f.source == "text":
            told_site = f.graph_id
            break
    if not told_site:
        return new_lesion_id

    morphology_ids = {f.graph_id for f in group_facts if f.slot == "morphology" and f.graph_id and f.assertion == "present"}

    # shortcut: cùng vị trí graph hoặc vị trí cha/con theo PART_OF (lòng bàn tay ~ bàn tay) = cùng tổn thương đã có trong hồ sơ;
    # khi cần chính xác hơn thì hỏi người bệnh xác nhận.
    matching_ids: list[str] = []
    for lesion in lesions:
        if told_site not in get_site_ids(lesion):
            continue
        # cùng vùng nhưng khác hình thái (vết xước mới vs mảng đỏ cũ) là tổn thương khác; thiếu hình thái một bên thì chưa đủ để tách
        lesion_morphology = lesion.get("lesion_graph_ids")
        if morphology_ids and lesion_morphology and morphology_ids.isdisjoint(lesion_morphology):
            continue
        # tổn thương đợt cũ chỉ nối khi người bệnh nói rõ (existing_group), không nối chỉ vì trùng vùng
        if (get_lesion_age_days(lesion, today) or 0) > _SAME_EPISODE_DAYS:
            continue
        matching_ids.append(lesion["id"])

    if len(matching_ids) == 1:
        return matching_ids[0]
    return new_lesion_id


def get_old_lesion_id(fact: Fact, facts: list[Fact], patient_id: str, lesions: list[dict[str, Any]]) -> str:
    # nhóm cũ có thể là tổn thương hồ sơ (`lesion:<id>`) hoặc nhóm trong hội thoại (lấy id qua fact bất kỳ của nhóm đó)
    old_group = fact.evolves_from or ""
    for other in facts:
        if other.presentation_id == old_group:
            return get_lesion_id(other, facts, patient_id, lesions)
    if old_group.startswith(_PROFILE_LESION):
        return old_group.removeprefix(_PROFILE_LESION)
    return ""


def to_graph_fact(fact: Fact, facts: list[Fact], patient_id: str, lesions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Fact v3 → phần tử `facts` của `POST /internal/patient-facts/apply` (graph theo dõi theo vai trò graph core)."""
    lesions = lesions or []
    role = _GRAPH_ROLE.get(fact.slot, "")

    lesion_id = ""
    if role not in ("DRUG", "HISTORY"):
        lesion_id = get_lesion_id(fact, facts, patient_id, lesions)

    evolves_from = ""
    if lesion_id and fact.evolves_from:
        evolves_from = get_old_lesion_id(fact, facts, patient_id, lesions)

    # history của tổn thương/triệu chứng = đã hết, không phải đang có; với bệnh/thuốc là tiền sử nên vẫn ghi
    is_resolved_finding = fact.assertion == "history" and role not in ("HISTORY", "DRUG")
    present = fact.assertion != "absent" and not is_resolved_finding

    onset = None
    if fact.onset:
        onset = {"ago": fact.onset.ago, "unit": fact.onset.unit, "part": fact.onset.get_part(), "phrase": fact.onset.phrase}

    return {
        "role": role,
        "label": fact.text,
        "text_en": fact.text_en,
        "graph_id": fact.graph_id if fact.slot in SLOT_ROLES else None,
        "present": present,
        "of": "family" if fact.assertion == "family" else "self",
        "lesion_id": lesion_id or None,
        "scope": "skin" if lesion_id else "body",
        "evolves_from": evolves_from or None,
        "onset_text": fact.text if role == "COURSE" else "",
        "source_message_id": fact.source_ref or None,
        "onset": onset,
        "origin": "image" if fact.source == "image" else "text",
    }
