import asyncio
import json
import logging
import re
from typing import Any, Literal

from derma_shared.core_prediction import CorePrediction, PatientPresentation, PresentationRole
from langchain_core.messages import SystemMessage
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field, model_validator

from app.common.messages import get_dialogue_history
from app.context.agent_context import AgentContext
from app.graph.v3.core_predict import SLOT_ROLES
from app.middleware.tool_step_events import emit_tool_step
from app.reasoning.structured_llm_calls import invoke_structured_with_retry
from app.state.v3.evidence_pool import TIER, Conflict, EvidenceItem, SourceRecord, ToolLog
from app.state.v3.pre_diagnosis_state import PreDiagnosisState, QuestionCandidate
from app.tools.hybrid_retrieval.kg import ExtractedEntity
from app.tools.v3.core_sources import call_logged, expand_diseases, search_book, search_cases

logger = logging.getLogger(__name__)

MAX_ROUNDS = 2
DIGEST_TEXT = 220
# đảo ngược để slot khai báo trước thắng: LESION -> morphology (không phải scale)
_SLOT_OF_ROLE = {role: slot for slot, role in reversed(SLOT_ROLES.items())}
# Model dẫn nguồn dạng [E1] hoặc [E1, E10].
_CITE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")


def get_cited_ids(text: str) -> list[str]:
    return list(dict.fromkeys(i.strip() for m in _CITE.finditer(text) for i in m.group(1).split(",")))


def keep_known_cites(text: str, ids: set[str]) -> str:
    def keep(m: re.Match[str]) -> str:
        known = [i.strip() for i in m.group(1).split(",") if i.strip() in ids]
        return f"[{', '.join(known)}]" if known else ""
    return _CITE.sub(keep, text).strip()

REFLECT_SYSTEM = """Bạn là bộ phận suy luận nội bộ của hệ thống tư vấn da liễu. Người bệnh không đọc phần này. Không chẩn đoán xác định.
Nhiệm vụ: đọc dữ kiện người bệnh, ứng viên từ graph đã duyệt, kho bằng chứng E# và mâu thuẫn, rồi chọn MỘT bước tiếp theo.

Mức tin cậy: A = graph đã duyệt (chỉ nguồn này được làm ứng viên) · B = đoạn sách / ca bệnh tham khảo · C = tín hiệu CNN · context = hồ sơ, đồ thị cũ.
Mỗi lần gọi nguồn trong lượt có mã S# (mục "Đã tra"); mỗi E# ghi "từ S#" và hạng trong kết quả của lần đó.
Chunk sách KHÔNG gắn bệnh: S# chỉ cho biết lần tra nào lấy ra nó; tự đọc nội dung để biết nó nói về bệnh gì. `graph_anchor` = cùng đoạn với bằng chứng graph.

Chọn `next`:
* "ask": còn thông tin người bệnh trả lời được và giúp phân biệt ứng viên, hoặc có mâu thuẫn mà người bệnh trả lời được. Điền `question` với `presentation_id` và `role` nằm trong danh sách "Có thể hỏi". Chỉ hỏi về đúng MỘT role. Người bệnh không biết hệ thống đang làm gì, nên đừng hỏi cụt lủn:
  - `ack`: 1-2 câu ghi nhận cụ thể điều người bệnh đã kể (vd "Mình đã ghi nhận bạn có một dát ở tay và hơi ngứa."), giọng ân cần.
  - `reason`: 1 câu giải thích vì sao cần biết thêm, bằng lời thường, không nêu tên bệnh (vd "Màu của dát giúp mình đối chiếu chính xác hơn với mô tả trong tài liệu.").
  - `text`: câu hỏi dễ hiểu, kèm vài lựa chọn ví dụ để người bệnh dễ trả lời.
  - Có mục "Cần xác nhận vị trí": vị trí đó do model ảnh đoán, chưa chắc là tổn thương cũ. Trước khi trả lời, hỏi (role SITE của nhóm đó) vết trong ảnh nằm ở đâu, có phải chỗ đã kể trước đây không; không tự coi là cùng một tổn thương.
* "retrieve": bằng chứng hiện có chưa đủ để giải thích ứng viên hoặc trả lời câu hỏi chung. Điền `tool_calls` (1-3 lời gọi), không lặp câu tra đã có trong "Đã tra":
  - hybrid_search: `query` ngắn một chủ đề, kèm `entities` (tên tiếng Anh `text`, tiếng Việt `vi`, `type`).
  - graph_expand: `disease_ids` (dạng disease:N) để xem mọi mẫu biểu hiện đã duyệt của bệnh đó, vd bệnh CNN gợi ý mà graph chưa ra.
  - similar_cases: `query` mô tả ca bệnh.
* "answer": đủ để trả lời, hoặc không còn gì đáng hỏi/tra.

`ranking`: chỉ disease_id có trong danh sách ứng viên graph, mỗi mục kèm E# làm căn cứ. `reply_notes` (khi next=answer): 2-4 câu tiếng Việt cho người bệnh, giải thích phần tham khảo từ sách/ca bệnh, mỗi câu dẫn [E#]; không nêu bệnh ngoài danh sách ứng viên như kết luận.

{context}"""


class CallSpec(BaseModel):
    tool: Literal["hybrid_search", "graph_expand", "similar_cases"]
    # Bắt buộc trong schema: để mặc định thì model chỉ gửi `tool` (đo thật với gemma-4-26b).
    query: str = Field(description="Câu tra ngắn một chủ đề; graph_expand để chuỗi rỗng")
    entities: list[ExtractedEntity] = Field(default_factory=lambda: list[ExtractedEntity](), description="Thực thể của query: text tiếng Anh, vi tiếng Việt, type")
    disease_ids: list[str] = Field(default_factory=lambda: list[str]())

    @model_validator(mode="after")
    def check_args(self) -> "CallSpec":
        if self.tool in ("hybrid_search", "similar_cases") and not self.query.strip():
            raise ValueError(f"{self.tool} phải có query")
        if self.tool == "graph_expand" and not self.disease_ids:
            raise ValueError("graph_expand phải có disease_ids")
        return self


class AskSpec(BaseModel):
    presentation_id: str
    role: PresentationRole
    # Không có giá trị mặc định: model nhỏ bỏ qua trường tuỳ chọn (đo thật: `ack` luôn rỗng khi có mặc định).
    ack: str = Field(max_length=300, description="1-2 câu ghi nhận điều người bệnh đã kể")
    reason: str = Field(max_length=200, description="1 câu vì sao cần hỏi, không nêu tên bệnh")
    text: str = Field(max_length=250, description="Câu hỏi kèm vài lựa chọn ví dụ")


class RankSpec(BaseModel):
    disease_id: str
    cites: list[str] = Field(default_factory=lambda: list[str]())


class Reflection(BaseModel):
    """Bản ghi NỘI BỘ: bước tiếp theo của vòng suy luận."""

    # Model điền khoá theo thứ tự chữ cái: tên trường đặt sao cho `reasoning` đứng trước `reply_notes` và `tool_calls`
    # (đo thật: gemma-4-26b điền `calls`/`answer_notes` (tên cũ) rỗng trước khi lập luận rồi mới chọn retrieve/answer).
    next: Literal["retrieve", "ask", "answer"]
    question: AskSpec | None = None
    # Không có mặc định: model bỏ qua trường tuỳ chọn (đo thật: ranking luôn rỗng khi có mặc định).
    ranking: list[RankSpec] = Field(description="Ứng viên graph theo thứ tự, mỗi mục kèm E#; chưa có ứng viên thì []")
    reasoning: str = Field(default="", description="1-3 câu: vì sao chọn bước này")
    # Không có giá trị mặc định: model nhỏ bỏ qua trường tuỳ chọn.
    reply_notes: str = Field(description="Khi next=answer: 2-4 câu cho người bệnh, mỗi câu dẫn [E#]. Bước khác: chuỗi rỗng")
    tool_calls: list[CallSpec] = Field(default_factory=lambda: list[CallSpec](), description="Khi next=retrieve: 1-3 lời gọi")

    @model_validator(mode="before")
    @classmethod
    def drop_unused(cls, data: Any) -> Any:
        # Model hay điền chỗ trống cho trường không dùng (vd tool_calls query rỗng khi next=ask): bỏ trước khi kiểm để không hỏng cả kết quả.
        if isinstance(data, dict):
            data = dict(data)  # pyright: ignore[reportUnknownArgumentType]
            if data.get("next") != "retrieve":
                data["tool_calls"] = []
            if data.get("next") == "answer":
                data["question"] = None
        return data  # pyright: ignore[reportUnknownVariableType]

    @model_validator(mode="after")
    def check_next(self) -> "Reflection":
        # Lỗi ở đây thành lỗi parse: `invoke_structured_with_retry` cho model làm lại với thông báo này.
        if self.next == "ask" and self.question is None:
            raise ValueError("next=ask phải có question")
        if self.next == "retrieve" and not self.tool_calls:
            raise ValueError("next=retrieve phải có ít nhất 1 phần tử trong tool_calls; không cần tra thì chọn ask hoặc answer")
        if self.next == "answer" and not self.reply_notes.strip():
            raise ValueError("next=answer phải có reply_notes dẫn [E#]")
        return self


def get_askable(presentations: list[PatientPresentation], asked: list[str], conflicts: list[Conflict] | None = None,
                pending_link: dict[str, Any] | None = None) -> dict[str, list[str]]:
    # Vai trò đang mâu thuẫn được hỏi lại dù đã có dữ kiện; chỉ một lần (khoá `asked` như câu hỏi thường).
    disputed = {(c.presentation_id, c.role) for c in conflicts or [] if c.presentation_id and c.role}
    out: dict[str, list[str]] = {}
    if pending_link and f"{pending_link['presentation_id']}:SITE" not in asked:
        out[pending_link["presentation_id"]] = ["SITE"]
    for p in presentations:
        if not any(o.source == "text" for o in p.components):
            continue
        observed = {o.role for o in p.components}
        roles = [r for r in _SLOT_OF_ROLE if (r not in observed or (p.presentation_id, r) in disputed)
                 and f"{p.presentation_id}:{r}" not in asked]
        if roles:
            out[p.presentation_id] = roles
    return out


def build_reflect_context(state: PreDiagnosisState, items: list[EvidenceItem], askable: dict[str, list[str]]) -> str:
    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]
    payload = state.get("core_prediction")
    prediction = CorePrediction.model_validate(payload) if payload else None
    graph_ids = {i.key: i.id for i in items}
    lines = ["## Nhóm tổn thương của người bệnh"]
    for p in presentations:
        obs = "; ".join(f"{o.role}={o.text}{'' if o.present else ' (KHÔNG có)'} [{o.source}]" for o in p.components)
        lines.append(f"- {p.presentation_id}: {obs}")
    lines.append("\n## Ứng viên graph (mức A)")
    for c in prediction.candidates if prediction else []:
        lines.append(f"- {c.disease_id} {c.name}: nhóm {c.match.patient_presentation_id}, khớp {c.match.coverage}, "
                     f"thiếu {c.match.missing or '—'}, căn cứ {graph_ids.get(f'graph:{c.disease_id}:{c.match.evidence.id}')}")
    if not prediction or not prediction.candidates:
        lines.append("- (không có)")
    lines.append("\n## Đã tra trong lượt này")
    by_call: dict[str, list[str]] = {}
    for i in items:
        for ref in i.calls:
            by_call.setdefault(ref.call, []).append(i.id)
    for log in (ToolLog.model_validate(x) for x in state.get("tool_calls", [])):
        what = log.input.get("query") or log.input.get("disease_ids") or log.input.get("presentations") or ""
        got = f"lỗi {log.error}" if log.error else (", ".join(by_call.get(log.id, [])) or "không có kết quả")
        lines.append(f"- {log.id} [{log.node}{f' vòng {log.round}' if log.round else ''}] {log.tool} {what!r} ({log.purpose}) → {got}")
    lines.append("\n## Kho bằng chứng")
    for i in items:
        found = "; ".join(f"{r.call}#{r.rank}" if r.rank else r.call for r in i.calls)
        flags = " graph_anchor" if i.graph_anchor else ""
        lines.append(f"- {i.id} [{TIER[i.source]}/{i.source}{flags}] {i.title} {i.pages} | từ {found or '—'} | {i.text[:DIGEST_TEXT]}")
    conflicts = [Conflict.model_validate(c) for c in state.get("conflicts", [])]
    lines.append("\n## Mâu thuẫn (code phát hiện)")
    lines += [f"- {c.kind} {c.presentation_id or ''} {c.role or ''}: {c.detail} {c.refs or ''}" for c in conflicts] or ["- (không có)"]
    pending = state.get("pending_link") or {}
    if pending:
        lines.append("\n## Cần xác nhận vị trí (chưa ghi vào hồ sơ)")
        lines.append(f"- {pending['presentation_id']}: vị trí model ảnh nhìn ra trùng tổn thương cũ ở \"{pending['site']}\"")
    lines.append("\n## Có thể hỏi (presentation_id: role)")
    lines += [f"- {pid}: {', '.join(roles)}" for pid, roles in askable.items()] or ["- (không còn)"]
    rounds = state.get("rounds", 0)
    lines.append(f"\n## Vòng tra thêm: đã dùng {rounds}/{MAX_ROUNDS}")
    return "\n".join(lines)


def build_ack(state: PreDiagnosisState, presentation_id: str) -> str:
    group = next((PatientPresentation.model_validate(p) for p in state.get("presentations", [])
                  if p.get("presentation_id") == presentation_id), None)
    told = list(dict.fromkeys(c.text for c in group.components if c.present)) if group else []
    return f"Mình đã ghi nhận bạn mô tả {', '.join(told)}." if told else "Cảm ơn bạn đã chia sẻ."


def get_call_key(tool: str, args: dict[str, Any]) -> str:
    key = {"query": str(args.get("query") or "").strip().lower(), "disease_ids": sorted(args.get("disease_ids") or [])}
    return f"{tool}({json.dumps(key, sort_keys=True, ensure_ascii=False)})"



def check_reflection(result: Reflection, state: PreDiagnosisState, items: list[EvidenceItem], askable: dict[str, list[str]]) -> tuple[dict[str, Any], list[str]]:
    """Code kiểm đầu ra của LLM; trả cập nhật state và các ghi chú về phần đã bỏ."""
    notes: list[str] = []
    payload = state.get("core_prediction")
    candidate_ids = {c.disease_id for c in CorePrediction.model_validate(payload).candidates} if payload else set[str]()
    ids = {i.id for i in items}
    ranking = []
    for r in result.ranking:
        # model hay chép kèm tên ("disease:4592 chốc"): id là token đầu
        r.disease_id = r.disease_id.split()[0] if r.disease_id.strip() else r.disease_id
        if r.disease_id not in candidate_ids:
            notes.append(f"bỏ xếp hạng {r.disease_id}: không phải ứng viên graph")
            continue
        cites = [c for c in r.cites if c in ids]
        if len(cites) != len(r.cites):
            notes.append(f"bỏ trích dẫn lạ ở {r.disease_id}: {sorted(set(r.cites) - ids)}")
        ranking.append({"disease_id": r.disease_id, "cites": cites})
    reply_notes = keep_known_cites(result.reply_notes, ids)
    if reply_notes != result.reply_notes.strip():
        notes.append("bỏ mã E# không tồn tại trong reply_notes")
    # `reflection` giữ bản đã qua kiểm của code: node tools và answer chỉ đọc từ đây.
    reflection = {**result.model_dump(mode="json"), "ranking": ranking, "reply_notes": reply_notes, "tool_calls": [], "checks": notes}
    base = {"reflection": reflection}

    # Mọi lần gọi trong lượt (cả gather lẫn tools): reflect không được tra lại câu gather đã tra.
    rounds, done = state.get("rounds", 0), [get_call_key(log["tool"], log["input"]) for log in state.get("tool_calls", [])]
    if result.next == "retrieve":
        fresh = [c for c in result.tool_calls[:3] if get_call_key(c.tool, c.model_dump()) not in done]
        if fresh and rounds < MAX_ROUNDS:
            reflection["tool_calls"] = [c.model_dump(mode="json") for c in fresh]
            return base | {"decision": "retrieve_more", "rounds": rounds + 1, "question": {}}, notes
        notes.append("hết vòng tra cứu hoặc lời gọi trùng: chuyển sang trả lời")
    q = result.question
    if result.next in ("ask", "retrieve") and q:
        if q.role in askable.get(q.presentation_id, []):
            key = f"{q.presentation_id}:{q.role}"
            ack = q.ack.strip() or build_ack(state, q.presentation_id)
            if not q.ack.strip():
                notes.append("ack rỗng: code tự ghi nhận dữ kiện của nhóm")
            question: QuestionCandidate = {"node_id": key, "text": q.text, "ack": ack, "reason": q.reason.strip(),
                                           "presentation_id": q.presentation_id, "slot": _SLOT_OF_ROLE[q.role]}
            return base | {"decision": "ask", "question": question, "asked": [*state.get("asked", []), key]}, notes
        notes.append(f"bỏ câu hỏi {q.presentation_id}:{q.role}: không nằm trong danh sách có thể hỏi")
    return base | {"decision": "finalize", "finish_reason": "sufficient" if ranking else "insufficient", "question": {}}, notes


async def reflect_core(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    items = [EvidenceItem.model_validate(i) for i in state.get("evidence", [])]
    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]
    askable = get_askable(presentations, state.get("asked", []), [Conflict.model_validate(c) for c in state.get("conflicts", [])],
                          state.get("pending_link"))
    if not items and not askable:
        return {"decision": "finalize", "finish_reason": "insufficient", "question": {}, "reflection": {}}
    context = build_reflect_context(state, items, askable)
    messages = [SystemMessage(content=REFLECT_SYSTEM.replace("{context}", context)), *get_dialogue_history(state["messages"])]
    try:
        result = await invoke_structured_with_retry(runtime.context, Reflection, messages, temperature=0)
        update, notes = check_reflection(result, state, items, askable)
        if update["decision"] == "finalize" and result.next == "retrieve":
            # Code chặn lời gọi (trùng hoặc hết vòng): hỏi lại một lần, chỉ được ask/answer, để câu trả lời còn phần tham khảo.
            retry = SystemMessage(content="Không được tra thêm (lời gọi trùng hoặc hết vòng). Chọn next là ask hoặc answer.")
            result = await invoke_structured_with_retry(runtime.context, Reflection, [*messages, retry], temperature=0)
            update, more = check_reflection(result, state, items, askable)
            notes = [*notes, *more]
    except Exception as exc:  # noqa: BLE001
        logger.error("reflect: không có kết quả suy luận: %s", exc)
        return {"decision": "finalize", "finish_reason": "reflection_failed", "question": {},
                "reflection": {"error": str(exc), "context": context}}
    update["reflection"]["context"] = context
    pending = state.get("pending_link") or {}
    # Chỉ giữ nhóm ảnh lại khi lượt này thật sự hỏi xác nhận; không thì turn.py ghi nó thành tổn thương mới
    runtime.context.pending_link_held = bool(pending) and update.get("question", {}).get("presentation_id") == pending.get("presentation_id")
    if notes:
        logger.warning("reflect: đã sửa đầu ra LLM: %s", "; ".join(notes))
    await emit_tool_step(runtime.context, "reflect", {"round": state.get("rounds", 0)},
                         f"{result.next} → {update['decision']}: {result.reasoning}" + (f"\nKiểm: {'; '.join(notes)}" if notes else ""))
    return update


def route_after_reflect(state: PreDiagnosisState) -> str:
    return "tools" if state.get("decision") == "retrieve_more" else "answer"


async def run_calls(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    calls = [CallSpec.model_validate(c) for c in (state.get("reflection") or {}).get("tool_calls", [])]
    round_ = state.get("rounds", 0)
    jobs: list[tuple[CallSpec, Any]] = []
    for c in calls:
        if c.tool == "hybrid_search":
            jobs.append((c, search_book(c.query, c.entities)))
        elif c.tool == "similar_cases":
            jobs.append((c, search_cases(c.query, c.entities)))
        elif c.disease_ids:
            jobs.append((c, expand_diseases(c.disease_ids)))
        else:
            logger.warning("tools: bỏ lời gọi %s vì thiếu disease_ids", c.tool)
    start = len(state.get("tool_calls", []))
    results = await asyncio.gather(*(call_logged(f"S{start + i}", "tools", round_, c.tool, f"reflect vòng {round_}", c.model_dump(mode="json"), coro)
                                     for i, (c, coro) in enumerate(jobs, 1)))
    sources = list(state.get("sources", []))
    logs: list[ToolLog] = []
    for (c, _), (result, log) in zip(jobs, results, strict=True):
        logs.append(log)
        if result is None:
            continue
        data = [r.model_dump(mode="json") for r in result] if c.tool == "graph_expand" else result
        sources.append(SourceRecord(tool=c.tool, call=log.id, data=data).model_dump(mode="json"))
    await emit_tool_step(runtime.context, "tools", {"round": round_}, "\n".join(f"{log.tool}: {log.error or 'ok'}" for log in logs))
    return {"sources": sources, "tool_calls": [*state.get("tool_calls", []), *(log.model_dump(mode="json") for log in logs)]}
