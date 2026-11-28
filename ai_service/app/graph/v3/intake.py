import asyncio
import logging
from datetime import date, datetime
from typing import Any

from derma_shared.core_prediction import ValueQuery, ResolveValuesInput
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from app.common.messages import message_text
from app.config.settings import settings
from app.context.agent_context import AgentContext
from app.graph.v3.core_predict import SLOT_ROLES, build_presentations, image_source_ref
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.facts import Fact, merge_facts
from app.state.v3.pre_diagnosis_state import PreDiagnosisState, QuestionCandidate
from app.tools.v3.extract_slots import Slot, extract_slots
from app.deps import get_knowledge_client
from app.tools.v3.image_analysis import classify_images, describe_image
from app.tools.v3.load_history import load_history

logger = logging.getLogger(__name__)

async def _safe(name: str, coro: Any, default: Any) -> Any:
    # Một nhánh của khối 0 lỗi (VLM, CNN, LLM) thì bỏ nhánh đó, các nhánh còn lại vẫn cho dữ kiện.
    try:
        return await coro
    except Exception as exc:  # noqa: BLE001
        logger.warning("intake: nhánh %s lỗi: %s", name, exc)
        return default


def dedupe_slots(slots: list[Slot]) -> list[Slot]:
    """Model đôi khi ghi một chi tiết hai lần (một bản kèm onset): giữ một bản, ưu tiên bản có onset."""
    kept: dict[tuple[object, ...], Slot] = {}
    for slot in slots:
        key = (slot.source, slot.ref, slot.slot, slot.text.strip().lower(), slot.assertion,
               slot.presentation_key, slot.existing_group, slot.evolves_from)
        if key not in kept or (slot.onset and not kept[key].onset):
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
            slot=slot.slot, text=slot.text.strip(), text_en=slot.text_en.strip(),
            source=slot.source, assertion=slot.assertion, source_ref=source_ref, presentation_id=presentation_id, onset=slot.onset,
        ))
    return facts


def render_facts(facts: list[Fact]) -> str:
    def line(f: Fact) -> str:
        node = f" → {f.graph_id}" if f.graph_id else ""
        flag = f" [{f.assertion}]" if f.assertion != "present" else ""
        return f"- {f.slot}: {f.text}{node} · {f.source}{flag}"

    return "\n".join(line(f) for f in facts) or "(không có dữ kiện mới)"


def label_question(asked_text: str, question: QuestionCandidate, groups: list[str]) -> str:
    # câu hỏi kèm số [N#] để câu trả lời mô tả thêm tổn thương đó dùng existing_group, không tạo nhóm mới
    target = question.get("presentation_id")
    if not asked_text or target not in groups:
        return asked_text
    return f"{asked_text} (về tổn thương [N{groups.index(target) + 1}])"


def describe_lesions(lesions: list[dict[str, Any]], graph_facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gắn tóm tắt dấu hiệu hiện hành và ngày ghi nhận gần nhất vào từng tổn thương cũ để đưa vào bước trích."""
    out: list[dict[str, Any]] = []
    for lesion in lesions:
        own = [f for f in graph_facts if f.get("lesion_id") == lesion.get("id") and f.get("present") is not False]
        labels = list(dict.fromkeys(f.get("label") or "" for f in own if f.get("label")))
        last = max((f.get("last_confirmed_at") or "" for f in own), default="")
        morphology = sorted({f["graph_id"] for f in own if f.get("role") == "LESION" and f.get("graph_id")})
        out.append({**lesion, "summary": " · ".join(labels) or lesion.get("site_text", ""), "last_confirmed": last,
                    "lesion_graph_ids": morphology})
    return out


def get_lesion_age_days(lesion: dict[str, Any], today: date | None = None) -> int | None:
    last = lesion.get("last_confirmed") or ""
    if len(last) < 10:
        return None
    return ((today or datetime.now().astimezone().date()) - date.fromisoformat(last[:10])).days


def render_known_groups(known: list[Fact], lesions: list[dict[str, Any]] | None = None,
                        today: date | None = None) -> tuple[list[str], list[str]]:
    """Fact đã biết theo tổn thương [N#] (hội thoại này, rồi hồ sơ) để bước trích chỉ được tổn thương cũ; trả kèm presentation_id theo thứ tự N."""
    told = [f for f in known if f.source != "history"]
    groups = list(dict.fromkeys(f.presentation_id for f in told if f.presentation_id))

    def item(f: Fact) -> str:
        return f"{f.slot}: {f.text}" + ("" if f.assertion == "present" else f" ({f.assertion})")

    lines = [f"[N{n}] " + ", ".join(item(f) for f in told if f.presentation_id == gid) for n, gid in enumerate(groups, 1)]
    for lesion in lesions or []:
        age = get_lesion_age_days(lesion, today)
        # quá lâu thì luôn là tổn thương mới: không cho LLM chọn (LLM bỏ qua ngày khi tự so)
        if not lesion.get("summary") or (age is not None and age > _OLD_EPISODE_DAYS):
            continue
        groups.append(_PROFILE_LESION + lesion["id"])
        tag = "hồ sơ, đợt cũ" if age is not None and age > _SAME_EPISODE_DAYS else "hồ sơ"
        when = f", {age} ngày trước" if age is not None else ""
        lines.append(f"[N{len(groups)}] ({tag}{when}) {lesion['summary']}")
    lines += [f"{f.slot}: {f.text} ({f.assertion})" for f in told if not f.presentation_id]
    return lines, groups


async def _load_history(patient_id: str) -> dict[str, Any]:
    return await get_knowledge_client().get_patient_facts(patient_id) if patient_id else {}


async def resolve_graph_values(facts: list[Fact]) -> None:
    # Chuẩn hoá một lần theo bộ từ vựng graph core; so khớp graph và graph theo dõi dùng lại `graph_id`, không tra chữ lại.
    targets = [f for f in facts if f.slot in SLOT_ROLES and f.text and f.assertion in ("present", "absent")]
    if not targets:
        return
    body = ResolveValuesInput(items=[ValueQuery(role=SLOT_ROLES[f.slot], text=f.text[:120], text_en=f.text_en[:120]) for f in targets])
    result = await get_knowledge_client().resolve_values(body)
    for fact, item in zip(targets, result.items, strict=True):
        fact.graph_id = item.graph_id


async def _describe_all(keys: list[str]) -> tuple[list[Slot], list[str]]:
    results = await asyncio.gather(*(_safe("vision", describe_image(k, i), ([], None)) for i, k in enumerate(keys, 1)))
    slots = [s for found, _ in results for s in found]
    issues = [f"ảnh {i}: {issue}" for i, (_, issue) in enumerate(results, 1) if issue]
    return slots, issues


async def intake(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    messages = state["messages"]
    upto = state.get("facts_upto", 0)
    if upto > len(messages):
        logger.warning("facts_upto=%d lớn hơn số tin nhắn %d, trích lại từ đầu", upto, len(messages))
        upto = 0
    fresh = [m for m in messages[upto:] if isinstance(m, HumanMessage) and message_text(m).strip()]
    known = [Fact.model_validate(x) for x in state.get("facts", [])]
    keys = ctx.image_keys
    text_inputs = [message_text(m) for m in fresh]
    if keys:
        # Tên file và khoá lưu trữ do turn gắn vào, không phải lời mô tả của người bệnh.
        text_inputs = [value.partition("\n\n[Ảnh đính kèm]\n")[0] for value in text_inputs]
        fresh = [message for message, value in zip(fresh, text_inputs, strict=True) if value.strip()]
        text_inputs = [value for value in text_inputs if value.strip()]
    first_turn = "facts_upto" not in state
    # Hồ sơ nạp trước bước trích (chỉ lượt đầu) để tổn thương của lần tư vấn trước có số [N#] cho người bệnh kể tiếp.
    graph_facts: dict[str, Any] = await _safe("history", _load_history(ctx.patient_profile_id), {}) if first_turn else {}
    lesions: list[dict[str, Any]] = (describe_lesions(graph_facts.get("lesions", []), graph_facts.get("facts", [])) if first_turn
                                     else state.get("patient_presentations", []))
    known_text, known_groups = render_known_groups(known, lesions)

    # chỉ khi lượt trước thật sự hỏi (decision ask); finalize cũng lưu `question` nhưng không gửi cho người bệnh
    question = state.get("question") or {}
    # chỉ câu người bệnh thấy: `topic` (dấu hiệu gốc) có thể khác câu LLM đã diễn đạt
    asked_text = question.get("text", "") if state.get("decision") == "ask" else ""

    # nhóm A song song: chữ ‖ mô tả ảnh ‖ CNN
    text_slots, (image_slots, image_issues), cnn = await asyncio.gather(
        _safe("extract_slots", extract_slots(ctx, text_inputs, known_text, label_question(asked_text, question, known_groups)), []),
        _describe_all(keys) if keys else asyncio.sleep(0, ([], [])),
        _safe("cnn", classify_images(keys, per_image=True, model_id=ctx.image_model), []) if keys else asyncio.sleep(0, []),
    )
    slots: list[Slot] = dedupe_slots([*text_slots, *image_slots])
    for slot in slots:
        if slot.evolves_from and slot.existing_group:
            # model hay ghi cả hai dù prompt cấm; evolves_from cụ thể hơn (trạng thái mới của N), giữ nó để không gộp về node cũ
            slot.existing_group = None
            slot.presentation_key = slot.presentation_key or slot.evolves_from
    new = build_facts(slots, [m.id or "" for m in fresh], keys)
    for slot, fact in zip(slots, new, strict=True):
        if slot.evolves_from and not slot.existing_group and fact.presentation_id:
            if slot.evolves_from <= len(known_groups):
                fact.evolves_from = known_groups[slot.evolves_from - 1]
            else:
                logger.warning("intake: evolves_from N%d ngoài phạm vi %d nhóm, bỏ liên kết diễn tiến", slot.evolves_from, len(known_groups))
        if slot.existing_group:
            if slot.existing_group <= len(known_groups):
                fact.presentation_id = known_groups[slot.existing_group - 1]
            else:
                # model bịa số nhóm không có (hay gặp khi danh sách rỗng): coi là tổn thương mới, các slot cùng số vẫn đi chung
                logger.warning("intake: existing_group N%d ngoài phạm vi %d nhóm, coi là tổn thương mới", slot.existing_group, len(known_groups))
                fact.presentation_id = f"{fact.source_ref}:new{slot.existing_group}" if fact.source_ref else None
    # thời gian kể riêng ("từ tối qua" thành slot duration không nhóm): tin chỉ có một tổn thương mới thì đó là lúc tổn thương đó bắt đầu
    loose = [f.onset for f in new if f.slot == "duration" and f.onset and not f.presentation_id and f.source == "text"]
    lesion_groups = {f.presentation_id for f in new if f.slot in ("morphology", "scale") and f.presentation_id and f.source == "text"}
    if len(loose) == 1 and len(lesion_groups) == 1:
        for fact in new:
            if fact.presentation_id in lesion_groups and fact.slot in ("morphology", "scale") and not fact.onset:
                fact.onset = loose[0]
    # cả nhóm diễn tiến cùng trỏ về tổn thương cũ, kể cả chi tiết model quên ghi evolves_from
    evolving = {f.presentation_id: f.evolves_from for f in new if f.evolves_from and f.presentation_id}
    for fact in new:
        if fact.presentation_id in evolving and not fact.evolves_from:
            fact.evolves_from = evolving[fact.presentation_id]
    resume_id = None
    if asked_text:
        target = question.get("presentation_id")
        reply_ref = fresh[-1].id if fresh else None
        if target and reply_ref and any(f.presentation_id == target and f.source == "text" for f in known):
            # Nhóm trong câu trả lời không có hình thái riêng (vd "ngứa, đóng vảy vàng") đang tả tổn thương được hỏi.
            answered = {f.presentation_id for sl, f in zip(slots, new, strict=True) if sl.answers_question and f.slot == question.get("slot")}
            with_lesion = {f.presentation_id for f in new if f.slot == "morphology" and f.presentation_id} - answered
            for slot, fact in zip(slots, new, strict=True):
                answers = slot.answers_question and fact.slot == question.get("slot")
                # đã chỉ rõ tổn thương cũ khác (existing_group) thì không kéo về tổn thương được hỏi
                loose = fact.presentation_id not in with_lesion and fact.slot in _GROUPED_SLOTS and not slot.existing_group
                # chi tiết của trạng thái mới (màu của vảy...) không bị kéo về tổn thương cũ dù trả lời đúng câu hỏi về nó
                if (answers or loose) and reply_ref == fact.source_ref and fact.presentation_id not in evolving:
                    if fact.source == "text" and fact.assertion in ("present", "absent"):
                        fact.presentation_id = target
                        resume_id = target
    await _safe("resolve_values", resolve_graph_values(new), None)
    history = load_history([*graph_facts.get("facts", []), *graph_facts.get("unmapped", [])])
    # lịch sử trước để lời kể của lượt này (source text) đè lên khi trùng khoá
    merged = merge_facts(merge_facts(history, known), new)
    if new or cnn or image_issues:
        cnn_line = ", ".join(f"{c['label']} {c['prob']:.0%}" for c in cnn[:3])
        extra = [f"CNN: {cnn_line}"] if cnn_line else []
        await emit_tool_step(ctx, "intake", {"new": len(new), "images": len(keys)}, "\n".join([render_facts(new), *extra, *image_issues]))
    # State của graph con mới mỗi lượt (chỉ `DIAG_KEYS` được nạp lại) nên không cần reset các key theo lượt.
    out: dict[str, Any] = {"facts": [f.model_dump(mode="json") for f in merged], "facts_upto": len(messages)}
    if first_turn:
        out["patient_presentations"] = lesions
    latest = next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)
    presentations = build_presentations([f for f in merged if f.source != "history"], (latest.id or "") if latest else "", keys)
    out["presentations"] = [p.model_dump(mode="json") for p in presentations]
    # Ảnh chỉ gửi ở một lượt; tín hiệu CNN giữ tới khi có ảnh mới.
    out["cnn_scores"] = cnn or state.get("cnn_scores", [])
    ctx.turn_images = [{"storage_key": key, "model": ctx.image_model or settings.SKIN_CNN_DEFAULT_MODEL,
                        "top_k": [{"label": c["label"], "score": c["prob"]} for c in cnn if c.get("image_index") == index]}
                       for index, key in enumerate(keys, 1) if any(c.get("image_index") == index for c in cnn)]
    # Graph theo dõi nhận fact mới của lượt (turn.py ghi cuối lượt); fact ảnh mang origin=image.
    reply_id = (latest.id or "") if latest else ""
    text_new = [f for f in new if f.source == "text"]
    graph_facts_new = text_new + attach_image_groups(new, merged, reply_id)
    pending = state.get("pending_link") or {}
    if pending and state.get("decision") == "ask" and question.get("presentation_id") == pending.get("presentation_id"):
        graph_facts_new += resolve_pending_link(pending["fact_group"], text_new, known)
    out["pending_link"] = {}
    held = find_pending_link(graph_facts_new, lesions, keys, reply_id)
    if held:
        out["pending_link"] = held
        group = [f for f in graph_facts_new if f.presentation_id == held["fact_group"]]
        graph_facts_new = [f for f in graph_facts_new if f.presentation_id != held["fact_group"]]
        ctx.pending_link_facts = [to_graph_fact(f, merged, ctx.patient_profile_id, lesions) for f in group if f.slot in _GRAPH_ROLE]
    ctx.turn_facts = [to_graph_fact(f, merged, ctx.patient_profile_id, lesions) for f in graph_facts_new if f.slot in _GRAPH_ROLE]
    return out


def find_pending_link(facts: list[Fact], lesions: list[dict[str, Any]], keys: list[str], reply_id: str) -> dict[str, Any] | None:
    """Nhóm chỉ có trong ảnh có vị trí (máy nhìn) trùng một tổn thương cũ: chưa nối, hỏi người bệnh trước."""
    for fact in facts:
        group = fact.presentation_id or ""
        if fact.source != "image" or fact.slot != "location" or not fact.graph_id or not group.startswith("image:"):
            continue
        old = [les for les in lesions if fact.graph_id in (les.get("site_related_graph_ids") or [les.get("site_graph_id")])]
        key, _, number = group.removeprefix("image:").rpartition(":")
        if not old or number == "0" or key not in keys:
            continue
        # id nhóm theo `build_presentations` để reflect hỏi đúng nhóm
        return {"presentation_id": f"{image_source_ref(reply_id, keys.index(key) + 1)}:{number}", "fact_group": group,
                "lesion_id": old[0]["id"], "site": old[0].get("site_text") or fact.text}
    return None


def resolve_pending_link(fact_group: str, text_new: list[Fact], known: list[Fact]) -> list[Fact]:
    """Lượt sau câu hỏi xác nhận: vị trí người bệnh vừa kể gắn vào nhóm ảnh (nối tổn thương cũ theo vị trí đó); không kể thì nhóm ảnh thành tổn thương mới."""
    for fact in text_new:
        if fact.slot == "location" and fact.graph_id:
            fact.presentation_id = fact_group  # cùng object trong `merged` nên get_lesion_id thấy vị trí này
    return [f for f in known if f.presentation_id == fact_group and f.source == "image" and f.slot != "location"]


def attach_image_groups(new: list[Fact], merged: list[Fact], reply_id: str) -> list[Fact]:
    """Fact ảnh để ghi graph: một nhóm ảnh + một nhóm lời kể chưa có hình thái thì gộp, slot lời kể đã có thì theo lời kể."""
    image = [f for f in new if f.source == "image"]
    image_groups = {f.presentation_id for f in image}
    text_groups = {f.presentation_id for f in new if f.source == "text" and f.presentation_id and f.slot in _GROUPED_SLOTS}
    # hình thái chưa khớp graph ("vết") không tạo được tổn thương nên vẫn tính là nhóm chưa có hình thái
    bare = [g for g in text_groups if not any(f.presentation_id == g and f.slot == "morphology" and f.graph_id for f in merged)]
    target = bare[0] if len(bare) == 1 and len(image_groups) == 1 else None
    told = {f.slot for f in merged if target and f.presentation_id == target and f.source == "text" and (f.graph_id or f.slot != "morphology")}
    # source_ref của fact ảnh là khoá ảnh; graph cần id tin nhắn
    return [f.model_copy(update={"source_ref": reply_id, **({"presentation_id": target} if target else {})})
            for f in image if not (target and f.slot in told)]


# presentation_id của fact người bệnh kể tiếp về tổn thương trong hồ sơ: phần sau là id PtPresentation.
_PROFILE_LESION = "lesion:"
# shortcut: ngưỡng cố định theo ngày, chưa xét loại bệnh (mạn tính kéo dài hơn); cần thì đặt ngưỡng theo bệnh trong graph.
_SAME_EPISODE_DAYS = 14  # trùng ngưỡng stale của knowledge: trong khoảng này là cùng đợt
_OLD_EPISODE_DAYS = 90  # quá ngưỡng không cho nối tổn thương cũ nữa
_GROUPED_SLOTS = ("color", "configuration", "location", "distribution", "symptom", "scale")
# Slot của bước trích → vai trò trên graph theo dõi (vai trò graph core, cộng các loại ngoài graph). Vảy chưa có vai trò graph: lưu như tổn thương thứ phát.
_GRAPH_ROLE = {**{slot: role for slot, role in SLOT_ROLES.items()}, "scale": "LESION", "drug": "DRUG", "disease": "HISTORY", "duration": "COURSE"}


def get_lesion_id(fact: Fact, facts: list[Fact], patient_id: str, lesions: list[dict[str, Any]], today: date | None = None) -> str:
    if not fact.presentation_id:
        return ""
    if fact.presentation_id.startswith(_PROFILE_LESION):
        return fact.presentation_id.removeprefix(_PROFILE_LESION)
    if any(f.evolves_from for f in facts if f.presentation_id == fact.presentation_id):
        # trạng thái mới của tổn thương cũ: luôn là node riêng, nối EVOLVES_TO; không để khớp vị trí kéo về chính node cũ
        return f"{patient_id}:{fact.presentation_id}"
    # chỉ vị trí người bệnh kể mới đủ chắc để nối tổn thương cũ; vị trí model ảnh nhìn ra phải hỏi lại (pending_link)
    site = next((f.graph_id for f in facts if f.slot == "location" and f.presentation_id == fact.presentation_id and f.graph_id
                 and f.source == "text"), None)
    # shortcut: cùng vị trí graph hoặc vị trí cha/con theo PART_OF (lòng bàn tay ~ bàn tay) = cùng tổn thương đã có trong hồ sơ;
    # khi cần chính xác hơn thì hỏi người bệnh xác nhận.
    # cùng vùng nhưng khác hình thái (vết xước mới vs mảng đỏ cũ) là tổn thương khác; thiếu hình thái một bên thì chưa đủ để tách
    morphology = {f.graph_id for f in facts if f.slot == "morphology" and f.presentation_id == fact.presentation_id
                  and f.graph_id and f.assertion == "present"}
    matching = [les["id"] for les in lesions if site and site in (les.get("site_related_graph_ids") or [les.get("site_graph_id")])
                and not (morphology and les.get("lesion_graph_ids") and morphology.isdisjoint(les["lesion_graph_ids"]))
                # tổn thương đợt cũ chỉ nối khi người bệnh nói rõ (existing_group), không nối chỉ vì trùng vùng
                and (get_lesion_age_days(les, today) or 0) <= _SAME_EPISODE_DAYS]
    if len(matching) == 1:
        return matching[0]
    # Nhóm mới: id duy nhất toàn cục nên ghép id bệnh nhân với mã nhóm trong hội thoại.
    return f"{patient_id}:{fact.presentation_id}"


def to_graph_fact(fact: Fact, facts: list[Fact], patient_id: str, lesions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Fact v3 → phần tử `facts` của `POST /internal/patient-facts/apply` (graph theo dõi theo vai trò graph core)."""
    role = _GRAPH_ROLE.get(fact.slot, "")
    lesion_id = get_lesion_id(fact, facts, patient_id, lesions or []) if role not in ("DRUG", "HISTORY") else ""
    evolves_from = ""
    if lesion_id and fact.evolves_from:
        # nhóm cũ có thể là tổn thương hồ sơ (`lesion:<id>`) hoặc nhóm trong hội thoại (lấy id qua fact bất kỳ của nhóm đó)
        old = next((f for f in facts if f.presentation_id == fact.evolves_from), None)
        evolves_from = (get_lesion_id(old, facts, patient_id, lesions or []) if old
                        else fact.evolves_from.removeprefix(_PROFILE_LESION) if fact.evolves_from.startswith(_PROFILE_LESION) else "")
    return {
        "role": role, "label": fact.text, "text_en": fact.text_en, "graph_id": fact.graph_id if fact.slot in SLOT_ROLES else None,
        # history của tổn thương/triệu chứng = đã hết, không phải đang có; với bệnh/thuốc là tiền sử nên vẫn ghi
        "present": fact.assertion != "absent" and not (fact.assertion == "history" and role not in ("HISTORY", "DRUG")), "of": "family" if fact.assertion == "family" else "self",
        "lesion_id": lesion_id or None, "scope": "skin" if lesion_id else "body", "evolves_from": evolves_from or None,
        "onset_text": fact.text if role == "COURSE" else "", "source_message_id": fact.source_ref or None,
        "onset": {"ago": fact.onset.ago, "unit": fact.onset.unit, "part": fact.onset.get_part(), "phrase": fact.onset.phrase} if fact.onset else None,
        "origin": "image" if fact.source == "image" else "text",
    }
