from typing import Any, Literal

from derma_shared.core_prediction import PresentationRole
from pydantic import BaseModel, Field

# A: graph đã duyệt (được tạo ứng viên) · B: tham khảo (sách, ca bệnh) · C: tín hiệu (CNN) · context: hồ sơ, đồ thị cũ
Tier = Literal["A", "B", "C", "context"]
# Một tên cho mỗi nguồn, dùng chung cho log, bản ghi nguồn, E# và lời gọi của reflect.
SourceName = Literal["graph_match", "graph_expand", "hybrid_search", "similar_cases", "patient_context", "cnn"]
# Nguồn có bản ghi thô: kết quả graph_match nằm ở `core_prediction`, CNN ở `cnn_scores`.
SourceTool = Literal["graph_expand", "hybrid_search", "similar_cases", "patient_context"]
TIER: dict[str, Tier] = {"graph_match": "A", "graph_expand": "A", "hybrid_search": "B", "similar_cases": "B", "cnn": "C", "patient_context": "context"}


class SourceRecord(BaseModel):
    """Kết quả thô của một lần gọi nguồn thành công; `label` dựng lại kho bằng chứng từ danh sách này."""

    tool: SourceTool
    call: str
    data: Any


class CallRef(BaseModel):
    # Lần gọi (S# trong `tool_calls`) đã lấy ra bằng chứng; `rank` là vị trí trong kết quả của chính lần gọi đó.
    call: str
    rank: int | None = None


class EvidenceItem(BaseModel):
    id: str = ""
    source: SourceName
    # Khoá khử trùng: chunk_id của sách, `graph:<bệnh>:<chứng cứ>` của graph.
    key: str
    title: str = ""
    pages: str = ""
    text: str = ""
    calls: list[CallRef] = Field(default_factory=lambda: list[CallRef]())
    # Chỉ chunk sách: chứa nguyên văn câu trích của một bằng chứng graph.
    graph_anchor: bool = False


class Conflict(BaseModel):
    kind: Literal["image_text", "cnn_graph", "self_correction"]
    # Có nhóm và vai trò thì reflect được phép hỏi lại đúng vai trò đó; có hỏi hay không do reflect quyết định.
    presentation_id: str | None = None
    role: PresentationRole | None = None
    # E# liên quan; self_correction để rỗng vì mâu thuẫn nằm giữa các tin nhắn của người bệnh, không phải bằng chứng.
    refs: list[str] = Field(default_factory=lambda: list[str]())
    detail: str


class ToolLog(BaseModel):
    id: str
    node: str
    round: int
    tool: SourceName
    # Vì sao gọi: nhóm tổn thương, ứng viên, mở rộng graph, reflect vòng n...
    purpose: str
    input: dict[str, Any]
    output: Any = None
    ms: int
    error: str | None = None
