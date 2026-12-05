from __future__ import annotations

from typing import Annotated, Any, Literal, NotRequired, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


# Giá trị là dict (model_dump của `facts.Fact`, `evidence_pool.*`) để checkpoint Postgres serialize được; node chuyển sang model khi đọc.
class PreDiagnosisState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    # Luồng intake → gather → label → reflect ⇄ tools → answer.
    # Giữ qua lượt (`DIAG_KEYS`): dữ kiện (gồm tiền sử, thuốc), tín hiệu CNN, tổn thương cũ của hồ sơ, câu đã hỏi và câu hỏi lượt trước.
    facts: NotRequired[list[dict[str, Any]]]
    facts_upto: NotRequired[int]
    cnn_scores: NotRequired[list[CnnScore]]
    # PtPresentation đã có trong graph bệnh nhân (wire `lesions`: `{id, site_text, site_graph_id, site_related_graph_ids}`), nạp ở lượt đầu để nối nhóm mới vào tổn thương cũ.
    patient_presentations: NotRequired[list[dict[str, Any]]]
    asked: NotRequired[list[str]]
    # số lượt hỏi liền nhau; reflect thôi hỏi khi chạm `MAX_ASKS_IN_ROW`, finalize đặt lại khi trả kết luận
    asks_in_row: NotRequired[int]
    # Nhóm chỉ có trong ảnh mà vị trí máy nhìn trùng tổn thương cũ: chưa ghi graph, chờ người bệnh xác nhận vị trí
    pending_link: NotRequired[dict[str, Any]]
    decision: NotRequired[Literal["ask", "finalize", "retrieve_more"]]
    question: NotRequired[QuestionCandidate]
    # Theo lượt: nhóm tổn thương, kết quả graph, kết quả thô từng nguồn (`evidence_pool.SourceRecord`), log gọi nguồn (`ToolLog`),
    # kho E# (`EvidenceItem`), mâu thuẫn (`Conflict`), đầu ra reflect đã qua kiểm, số vòng tra thêm
    presentations: NotRequired[list[dict[str, Any]]]
    # dữ kiện không gắn tổn thương (`PatientComponent`): triệu chứng toàn thân, thời gian, thuốc, bệnh đã có
    findings: NotRequired[list[dict[str, Any]]]
    # câu hỏi kiến thức của lượt này ("có lây không?"): gather tra sách theo nguyên câu, answer trả lời trước
    questions: NotRequired[list[str]]
    core_prediction: NotRequired[dict[str, Any] | None]
    sources: NotRequired[list[dict[str, Any]]]
    tool_calls: NotRequired[list[dict[str, Any]]]
    evidence: NotRequired[list[dict[str, Any]]]
    conflicts: NotRequired[list[dict[str, Any]]]
    reflection: NotRequired[dict[str, Any]]
    rounds: NotRequired[int]
    finish_reason: NotRequired[Literal["reflection_failed", "sufficient", "insufficient"]]


class CnnScore(TypedDict):
    image_index: NotRequired[int]
    rank: NotRequired[int]
    label: str
    prob: float
    disease_id: str | None


class QuestionCandidate(TypedDict, total=False):
    # Khoá `<presentation_id>:<role>` ghi vào `asked` để không hỏi lại.
    node_id: str
    ack: str
    reason: str
    text: str
    # intake lượt sau gắn câu trả lời vào đúng nhóm và slot này.
    presentation_id: str
    slot: str


# Phần state giữ lại giữa các lượt (`ChatState.diag`).
DIAG_KEYS = ("facts", "facts_upto", "cnn_scores", "patient_presentations", "asked", "asks_in_row", "decision", "question", "pending_link")
