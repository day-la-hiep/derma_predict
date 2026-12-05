import asyncio
import json
import logging
import re
from typing import Any, Literal

from derma_shared.core_prediction import CorePrediction, PatientComponent, PatientPresentation, PresentationRole
from langchain_core.messages import SystemMessage
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field, model_validator

from app.common.messages import get_dialogue_history
from app.context.agent_context import AgentContext
from app.graph.v3.core_predict import BODY_GROUP, SLOT_ROLES
from app.middleware.tool_step_events import emit_tool_step
from app.reasoning.structured_llm_calls import invoke_structured_with_retry
from app.state.v3.evidence_pool import TIER, Conflict, EvidenceItem, SourceRecord, ToolLog
from app.state.v3.pre_diagnosis_state import PreDiagnosisState, QuestionCandidate
from app.tools.hybrid_retrieval.kg import ExtractedEntity
from app.tools.v3.core_sources import call_logged, expand_diseases, search_book

logger = logging.getLogger(__name__)

MAX_ROUNDS = 2
# Hỏi liền 2 lượt thì lượt sau buộc trả kết luận, tránh người bệnh bị hỏi dồn mà chưa thấy kết quả
MAX_ASKS_IN_ROW = 2
DIGEST_TEXT = 220
# đảo ngược để slot khai báo trước thắng: LESION -> morphology (không phải scale)
_SLOT_OF_ROLE = {role: slot for slot, role in reversed(SLOT_ROLES.items())}
# Model dẫn nguồn dạng [E1] hoặc [E1, E10].
_CITE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")


def get_cited_ids(text: str) -> list[str]:
    cited: list[str] = []
    for match in _CITE.finditer(text):
        for evidence_id in match.group(1).split(","):
            evidence_id = evidence_id.strip()
            if evidence_id not in cited:
                cited.append(evidence_id)
    return cited


def keep_known_cites(text: str, ids: set[str]) -> str:
    def keep_known(match: re.Match[str]) -> str:
        known: list[str] = []
        for evidence_id in match.group(1).split(","):
            evidence_id = evidence_id.strip()
            if evidence_id in ids:
                known.append(evidence_id)
        if not known:
            return ""
        return f"[{', '.join(known)}]"

    return _CITE.sub(keep_known, text).strip()

REFLECT_SYSTEM = """Bạn là bộ phận suy luận nội bộ của hệ thống tư vấn da liễu. Người bệnh không đọc phần này. Không chẩn đoán xác định.
Nhiệm vụ: đọc dữ kiện người bệnh, câu hỏi của người bệnh (nếu có), ứng viên từ graph đã duyệt, kho bằng chứng E# và mâu thuẫn, rồi chọn MỘT bước tiếp theo.
Có mục "Câu hỏi của người bệnh": việc chính là trả lời được câu hỏi đó bằng bằng chứng E#; chỉ hỏi lại khi câu trả lời phụ thuộc vào tình trạng riêng của người bệnh.

Mức tin cậy: A = graph đã duyệt (chỉ nguồn này được làm ứng viên) · B = đoạn giáo trình · C = tín hiệu CNN · context = hồ sơ, đồ thị cũ.
Mỗi lần gọi nguồn trong lượt có mã S# (mục "Đã tra"); mỗi E# ghi "từ S#" và hạng trong kết quả của lần đó.
Chunk sách KHÔNG gắn bệnh: S# chỉ cho biết lần tra nào lấy ra nó; tự đọc nội dung để biết nó nói về bệnh gì. `graph_anchor` = cùng đoạn với bằng chứng graph.

Chọn `next`:
* "ask": câu trả lời của người bệnh có thể đổi thứ hạng giữa các ứng viên đầu (vd role nằm trong "thiếu" của ứng viên đầu mà ứng viên khác không cần), hoặc có mâu thuẫn mà người bệnh trả lời được. Thông tin chỉ làm đầy hồ sơ mà không đổi thứ hạng thì không hỏi. Kết quả tạm thời vẫn được hiển thị kèm câu hỏi, nên điền `ranking` và `reply_notes` như khi answer. Điền `question` với `presentation_id` và `role` nằm trong danh sách "Có thể hỏi". Chỉ hỏi về đúng MỘT role. Người bệnh không biết hệ thống đang làm gì, nên đừng hỏi cụt lủn:
  - `ack`: 1-2 câu ghi nhận cụ thể điều người bệnh đã kể (vd "Mình đã ghi nhận bạn có một dát ở tay và hơi ngứa."), giọng ân cần.
  - `reason`: 1 câu giải thích vì sao cần biết thêm, bằng lời thường, không nêu tên bệnh (vd "Màu của dát giúp mình đối chiếu chính xác hơn với mô tả trong tài liệu.").
  - `text`: câu hỏi dễ hiểu, kèm vài lựa chọn ví dụ để người bệnh dễ trả lời.
  - Có mục "Cần xác nhận vị trí": vị trí đó do model ảnh đoán, chưa chắc là tổn thương cũ. Trước khi trả lời, hỏi (role SITE của nhóm đó) vết trong ảnh nằm ở đâu, có phải chỗ đã kể trước đây không; không tự coi là cùng một tổn thương.
* "retrieve": bằng chứng hiện có chưa đủ để giải thích ứng viên hoặc trả lời câu hỏi của người bệnh (câu tra viết rõ tên bệnh/dấu hiệu, không dùng "bệnh đó", "nó"). Điền `tool_calls` (1-3 lời gọi), không lặp câu tra đã có trong "Đã tra":
  - hybrid_search: `query` ngắn một chủ đề, kèm `entities` (tên tiếng Anh `text`, tiếng Việt `vi`, `type`).
  - graph_expand: `disease_ids` (dạng disease:N) để xem mọi mẫu biểu hiện đã duyệt của bệnh đó, vd bệnh CNN gợi ý mà graph chưa ra.
* "answer": đủ để trả lời, hoặc không còn gì đáng hỏi/tra. Bằng chứng không nói tới câu hỏi thì vẫn answer và ghi rõ trong reply_notes là tài liệu chưa đề cập.

`ranking`: chỉ disease_id có trong danh sách ứng viên graph, mỗi mục kèm E# làm căn cứ.
`reply_notes` (khi next=answer hoặc ask): 2-4 câu gửi thẳng người bệnh (người không học y), xưng "mình", gọi "bạn":
  - Câu ngắn, từ thông thường, giọng ân cần. Thuật ngữ cần dùng thì giải thích ngay trong ngoặc, vd "dát (vùng da đổi màu, không gồ lên)".
  - Có câu hỏi của người bệnh: câu đầu trả lời thẳng câu hỏi theo tài liệu.
  - Nội dung: tài liệu nói gì liên quan tới đúng điều bạn ấy kể hoặc hỏi (vị trí, triệu chứng), rồi 1 lời khuyên cụ thể làm được ngay (vd hạn chế gãi, để ý xem có tiếp xúc chất lạ gần đây không, khi nào nên đi khám).
  - Nhắc tới bệnh thì dùng "có thể gặp trong ...", không khẳng định người bệnh mắc bệnh đó; bệnh ngoài danh sách ứng viên graph không được nêu như kết luận.
  - Mỗi câu kết thúc bằng [E#] làm nguồn. Không nhắc graph, mức A/B/C, mã S#, "ứng viên" hay cách hệ thống hoạt động.

{context}"""


class CallSpec(BaseModel):
    tool: Literal["hybrid_search", "graph_expand"]
    # Bắt buộc trong schema: để mặc định thì model chỉ gửi `tool` (đo thật với gemma-4-26b).
    query: str = Field(description="Câu tra ngắn một chủ đề; graph_expand để chuỗi rỗng")
    entities: list[ExtractedEntity] = Field(default_factory=lambda: list[ExtractedEntity](), description="Thực thể của query: text tiếng Anh, vi tiếng Việt, type")
    disease_ids: list[str] = Field(default_factory=lambda: list[str]())

    @model_validator(mode="after")
    def check_args(self) -> "CallSpec":
        if self.tool == "hybrid_search" and not self.query.strip():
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
    reply_notes: str = Field(description="Khi next=answer hoặc ask: 2-4 câu dễ hiểu gửi người bệnh, mỗi câu dẫn [E#]; ask chưa có bằng chứng thì chuỗi rỗng. retrieve: chuỗi rỗng")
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
                pending_link: dict[str, Any] | None = None, findings: list[PatientComponent] | None = None) -> dict[str, list[str]]:
    # Vai trò đang mâu thuẫn được hỏi lại dù đã có dữ kiện; chỉ một lần (khoá `asked` như câu hỏi thường).
    disputed: set[tuple[str, str]] = set()
    for conflict in conflicts or []:
        if conflict.presentation_id and conflict.role:
            disputed.add((conflict.presentation_id, conflict.role))

    askable: dict[str, list[str]] = {}
    if pending_link and f"{pending_link['presentation_id']}:SITE" not in asked:
        askable[pending_link["presentation_id"]] = ["SITE"]

    # mới kể dữ kiện rời ("da ngứa quá"), chưa tả tổn thương nào: chỉ hỏi có nổi gì trên da và ở đâu
    told_findings = any(not finding.source_ref.startswith("history:") for finding in findings or [])
    if told_findings and not presentations:
        open_roles = [role for role in ("LESION", "SITE") if f"{BODY_GROUP}:{role}" not in asked]
        if open_roles:
            askable[BODY_GROUP] = open_roles

    for presentation in presentations:
        told_by_patient = any(component.source == "text" for component in presentation.components)
        if not told_by_patient:
            continue
        observed_roles = {component.role for component in presentation.components}
        open_roles = []
        for role in _SLOT_OF_ROLE:
            is_unknown = role not in observed_roles or (presentation.presentation_id, role) in disputed
            already_asked = f"{presentation.presentation_id}:{role}" in asked
            if is_unknown and not already_asked:
                open_roles.append(role)
        if open_roles:
            askable[presentation.presentation_id] = open_roles
    return askable


# --- Ngữ cảnh cho reflect ---

def build_reflect_context(state: PreDiagnosisState, items: list[EvidenceItem], askable: dict[str, list[str]]) -> str:
    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]
    prediction_payload = state.get("core_prediction")
    prediction = CorePrediction.model_validate(prediction_payload) if prediction_payload else None
    tool_logs = [ToolLog.model_validate(log) for log in state.get("tool_calls", [])]
    conflicts = [Conflict.model_validate(c) for c in state.get("conflicts", [])]
    pending_link = state.get("pending_link") or {}

    lines = ["## Nhóm tổn thương của người bệnh"]
    for presentation in presentations:
        parts: list[str] = []
        for component in presentation.components:
            absent = "" if component.present else " (KHÔNG có)"
            parts.append(f"{component.role}={component.text}{absent} [{component.source}]")
        lines.append(f"- {presentation.presentation_id}: {'; '.join(parts)}")
    findings = [PatientComponent.model_validate(f) for f in state.get("findings", [])]
    if findings:
        parts = [f"{finding.role}={finding.text}{'' if finding.present else ' (KHÔNG có)'}" for finding in findings]
        lines.append(f"- dữ kiện ngoài tổn thương: {'; '.join(parts)}")

    questions = state.get("questions", [])
    if questions:
        lines.append("\n## Câu hỏi của người bệnh")
        lines.extend(f"- {question}" for question in questions)

    lines.append("\n## Ứng viên graph (mức A)")
    if not prediction or not prediction.candidates:
        lines.append("- (không có)")
    else:
        evidence_id_by_key = {item.key: item.id for item in items}
        for candidate in prediction.candidates:
            evidence_id = evidence_id_by_key.get(f"graph:{candidate.disease_id}")
            paths = sorted({item.path for item in candidate.matches if item.agrees})
            line = f"- {candidate.disease_id} {candidate.name}: điểm {candidate.score}, qua {', '.join(paths)}"
            match = candidate.match
            if match:
                line += (f"; mẫu khớp nhóm {match.patient_presentation_id}, {match.coverage}, thiếu {match.missing or '—'}, "
                         f"đã phủ định {match.contradicted or '—'}")
            lines.append(f"{line}, căn cứ {evidence_id}")

    lines.append("\n## Đã tra trong lượt này")
    evidence_ids_by_call: dict[str, list[str]] = {}
    for item in items:
        for ref in item.calls:
            evidence_ids_by_call.setdefault(ref.call, []).append(item.id)
    for log in tool_logs:
        searched = log.input.get("query") or log.input.get("disease_ids") or log.input.get("presentations") or ""
        if log.error:
            outcome = f"lỗi {log.error}"
        else:
            outcome = ", ".join(evidence_ids_by_call.get(log.id, [])) or "không có kết quả"
        round_label = f" vòng {log.round}" if log.round else ""
        lines.append(f"- {log.id} [{log.node}{round_label}] {log.tool} {searched!r} ({log.purpose}) → {outcome}")

    lines.append("\n## Kho bằng chứng")
    for item in items:
        call_labels = [f"{ref.call}#{ref.rank}" if ref.rank else ref.call for ref in item.calls]
        found_by = "; ".join(call_labels) or "—"
        flags = " graph_anchor" if item.graph_anchor else ""
        lines.append(f"- {item.id} [{TIER[item.source]}/{item.source}{flags}] {item.title} {item.pages} | từ {found_by} | {item.text[:DIGEST_TEXT]}")

    lines.append("\n## Mâu thuẫn (code phát hiện)")
    if not conflicts:
        lines.append("- (không có)")
    for conflict in conflicts:
        lines.append(f"- {conflict.kind} {conflict.presentation_id or ''} {conflict.role or ''}: {conflict.detail} {conflict.refs or ''}")

    if pending_link:
        lines.append("\n## Cần xác nhận vị trí (chưa ghi vào hồ sơ)")
        lines.append(f"- {pending_link['presentation_id']}: vị trí model ảnh nhìn ra trùng tổn thương cũ ở \"{pending_link['site']}\"")

    lines.append("\n## Có thể hỏi (presentation_id: role)")
    if not askable:
        lines.append("- (không còn)")
    for presentation_id, roles in askable.items():
        lines.append(f"- {presentation_id}: {', '.join(roles)}")

    lines.append(f"\n## Vòng tra thêm: đã dùng {state.get('rounds', 0)}/{MAX_ROUNDS}")
    lines.append(f"## Câu hỏi liên tiếp: đã hỏi {state.get('asks_in_row', 0)}/{MAX_ASKS_IN_ROW}")
    return "\n".join(lines)


# --- Kiểm đầu ra của LLM ---

def build_ack(state: PreDiagnosisState, presentation_id: str) -> str:
    told: list[str] = []
    for payload in state.get("presentations", []):
        if payload.get("presentation_id") != presentation_id:
            continue
        presentation = PatientPresentation.model_validate(payload)
        for component in presentation.components:
            if component.present and component.text not in told:
                told.append(component.text)
        break
    if not told:
        return "Cảm ơn bạn đã chia sẻ."
    return f"Mình đã ghi nhận bạn mô tả {', '.join(told)}."


def get_call_key(tool: str, args: dict[str, Any]) -> str:
    query = str(args.get("query") or "").strip().lower()
    disease_ids = sorted(args.get("disease_ids") or [])
    key = {"query": query, "disease_ids": disease_ids}
    return f"{tool}({json.dumps(key, sort_keys=True, ensure_ascii=False)})"


def check_ranking(ranking: list[RankSpec], candidate_ids: set[str], evidence_ids: set[str], notes: list[str]) -> list[dict[str, Any]]:
    checked: list[dict[str, Any]] = []
    for rank in ranking:
        # model hay chép kèm tên ("disease:4592 chốc"): id là token đầu
        if rank.disease_id.strip():
            rank.disease_id = rank.disease_id.split()[0]
        if rank.disease_id not in candidate_ids:
            notes.append(f"bỏ xếp hạng {rank.disease_id}: không phải ứng viên graph")
            continue
        known_cites = [cite for cite in rank.cites if cite in evidence_ids]
        if len(known_cites) != len(rank.cites):
            notes.append(f"bỏ trích dẫn lạ ở {rank.disease_id}: {sorted(set(rank.cites) - evidence_ids)}")
        checked.append({"disease_id": rank.disease_id, "cites": known_cites})
    return checked


def check_reflection(result: Reflection, state: PreDiagnosisState, items: list[EvidenceItem], askable: dict[str, list[str]]) -> tuple[dict[str, Any], list[str]]:
    """Code kiểm đầu ra của LLM; trả cập nhật state và các ghi chú về phần đã bỏ."""
    notes: list[str] = []
    prediction_payload = state.get("core_prediction")
    candidate_ids: set[str] = set()
    if prediction_payload:
        for candidate in CorePrediction.model_validate(prediction_payload).candidates:
            candidate_ids.add(candidate.disease_id)
    evidence_ids = {item.id for item in items}

    ranking = check_ranking(result.ranking, candidate_ids, evidence_ids, notes)
    reply_notes = keep_known_cites(result.reply_notes, evidence_ids)
    if reply_notes != result.reply_notes.strip():
        notes.append("bỏ mã E# không tồn tại trong reply_notes")

    # `reflection` giữ bản đã qua kiểm của code: node tools và answer chỉ đọc từ đây.
    reflection = {**result.model_dump(mode="json"), "ranking": ranking, "reply_notes": reply_notes, "tool_calls": [], "checks": notes}
    update: dict[str, Any] = {"reflection": reflection}
    rounds = state.get("rounds", 0)

    if result.next == "retrieve":
        # Mọi lần gọi trong lượt (cả gather lẫn tools): reflect không được tra lại câu gather đã tra.
        done_keys = [get_call_key(log["tool"], log["input"]) for log in state.get("tool_calls", [])]
        new_calls = [call for call in result.tool_calls[:3] if get_call_key(call.tool, call.model_dump()) not in done_keys]
        if new_calls and rounds < MAX_ROUNDS:
            reflection["tool_calls"] = [call.model_dump(mode="json") for call in new_calls]
            return update | {"decision": "retrieve_more", "rounds": rounds + 1, "question": {}}, notes
        notes.append("hết vòng tra cứu hoặc lời gọi trùng: chuyển sang trả lời")

    ask = result.question
    if result.next in ("ask", "retrieve") and ask:
        if ask.role in askable.get(ask.presentation_id, []):
            question = build_question(ask, state, notes)
            asked = [*state.get("asked", []), f"{ask.presentation_id}:{ask.role}"]
            return update | {"decision": "ask", "question": question, "asked": asked}, notes
        notes.append(f"bỏ câu hỏi {ask.presentation_id}:{ask.role}: không nằm trong danh sách có thể hỏi")

    finish_reason = "sufficient" if ranking else "insufficient"
    return update | {"decision": "finalize", "finish_reason": finish_reason, "question": {}}, notes


def build_question(ask: AskSpec, state: PreDiagnosisState, notes: list[str]) -> QuestionCandidate:
    ack = ask.ack.strip()
    if not ack:
        ack = build_ack(state, ask.presentation_id)
        notes.append("ack rỗng: code tự ghi nhận dữ kiện của nhóm")
    return {
        "node_id": f"{ask.presentation_id}:{ask.role}",
        "text": ask.text,
        "ack": ack,
        "reason": ask.reason.strip(),
        "presentation_id": ask.presentation_id,
        "slot": _SLOT_OF_ROLE[ask.role],
    }


# --- Node ---

async def reflect_core(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    items = [EvidenceItem.model_validate(i) for i in state.get("evidence", [])]
    presentations = [PatientPresentation.model_validate(p) for p in state.get("presentations", [])]
    conflicts = [Conflict.model_validate(c) for c in state.get("conflicts", [])]
    findings = [PatientComponent.model_validate(f) for f in state.get("findings", [])]
    askable = get_askable(presentations, state.get("asked", []), conflicts, state.get("pending_link"), findings)
    if askable and state.get("asks_in_row", 0) >= MAX_ASKS_IN_ROW:
        logger.info("reflect: đã hỏi %d lượt liền, lượt này chỉ trả kết luận", state.get("asks_in_row", 0))
        askable = {}
    if not items and not askable:
        return {"decision": "finalize", "finish_reason": "insufficient", "question": {}, "reflection": {}}

    context = build_reflect_context(state, items, askable)
    system = SystemMessage(content=REFLECT_SYSTEM.replace("{context}", context))
    messages = [system, *get_dialogue_history(state["messages"])]
    try:
        result = await invoke_structured_with_retry(ctx, Reflection, messages, temperature=0)
        update, notes = check_reflection(result, state, items, askable)
        if update["decision"] == "finalize" and result.next == "retrieve":
            # Code chặn lời gọi (trùng hoặc hết vòng): hỏi lại một lần, chỉ được ask/answer, để câu trả lời còn phần tham khảo.
            retry = SystemMessage(content="Không được tra thêm (lời gọi trùng hoặc hết vòng). Chọn next là ask hoặc answer.")
            result = await invoke_structured_with_retry(ctx, Reflection, [*messages, retry], temperature=0)
            update, retry_notes = check_reflection(result, state, items, askable)
            notes = [*notes, *retry_notes]
    except Exception as exc:  # noqa: BLE001
        logger.error("reflect: không có kết quả suy luận: %s", exc)
        return {"decision": "finalize", "finish_reason": "reflection_failed", "question": {},
                "reflection": {"error": str(exc), "context": context}}

    update["reflection"]["context"] = context
    pending_link = state.get("pending_link") or {}
    asked_presentation = update.get("question", {}).get("presentation_id")
    # Chỉ giữ nhóm ảnh lại khi lượt này thật sự hỏi xác nhận; không thì turn.py ghi nó thành tổn thương mới
    ctx.pending_link_held = bool(pending_link) and asked_presentation == pending_link.get("presentation_id")

    if notes:
        logger.warning("reflect: đã sửa đầu ra LLM: %s", "; ".join(notes))
    summary = f"{result.next} → {update['decision']}: {result.reasoning}"
    if notes:
        summary += f"\nKiểm: {'; '.join(notes)}"
    await emit_tool_step(ctx, "reflect", {"round": state.get("rounds", 0)}, summary)
    return update


def route_after_reflect(state: PreDiagnosisState) -> str:
    if state.get("decision") == "retrieve_more":
        return "tools"
    return "answer"


async def run_calls(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    reflection = state.get("reflection") or {}
    calls = [CallSpec.model_validate(c) for c in reflection.get("tool_calls", [])]
    round_ = state.get("rounds", 0)
    previous_logs = state.get("tool_calls", [])

    jobs: list[tuple[CallSpec, Any]] = []
    for call in calls:
        if call.tool == "hybrid_search":
            jobs.append((call, search_book(call.query, call.entities)))
        elif call.disease_ids:
            jobs.append((call, expand_diseases(call.disease_ids)))
        else:
            logger.warning("tools: bỏ lời gọi %s vì thiếu disease_ids", call.tool)

    logged_jobs = []
    for number, (call, coro) in enumerate(jobs, len(previous_logs) + 1):
        logged_jobs.append(call_logged(f"S{number}", "tools", round_, call.tool, f"reflect vòng {round_}",
                                       call.model_dump(mode="json"), coro))
    results = await asyncio.gather(*logged_jobs)

    sources = list(state.get("sources", []))
    logs: list[ToolLog] = []
    for (call, _), (result, log) in zip(jobs, results, strict=True):
        logs.append(log)
        if result is None:
            continue
        if call.tool == "graph_expand":
            data = [item.model_dump(mode="json") for item in result]
        else:
            data = result
        sources.append(SourceRecord(tool=call.tool, call=log.id, data=data).model_dump(mode="json"))

    summary = "\n".join(f"{log.tool}: {log.error or 'ok'}" for log in logs)
    await emit_tool_step(runtime.context, "tools", {"round": round_}, summary)
    all_logs = [*previous_logs, *(log.model_dump(mode="json") for log in logs)]
    return {"sources": sources, "tool_calls": all_logs}
