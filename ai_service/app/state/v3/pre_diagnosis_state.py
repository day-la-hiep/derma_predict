from __future__ import annotations

from typing import Annotated, Any, Literal, NotRequired, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from app.state.v3.facts import Assertion, Source


# Giá trị là dict (model_dump của `facts.Fact`, `diagnosis.*`) để checkpoint Postgres serialize được; node chuyển sang model khi đọc.
class PreDiagnosisState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    facts: NotRequired[list[FactPayload]]
    facts_upto: NotRequired[int]
    # Khối 0: nhãn CNN của ảnh [{label, prob, disease_id}], bệnh / thuốc từ tiền sử, mention link chưa chắc (khối 5 hỏi lại)
    cnn_scores: NotRequired[list[CnnScore]]
    history_diseases: NotRequired[list[HistoryDisease]]
    recent_drugs: NotRequired[list[RecentDrug]]
    ambiguous: NotRequired[list[AmbiguousEntity]]
    # Ảnh của lượt này không dùng được (mờ, quá nhỏ): khối hỏi thêm nhắc gửi lại; không giữ sang lượt sau
    image_issues: NotRequired[list[str]]
    hypotheses: NotRequired[list[dict[str, Any]]]
    # bệnh LLM đề xuất ở lượt đầu có dữ kiện, giữ qua các lượt
    proposed: NotRequired[list[DiseaseScore]]
    hypothesis_scores: NotRequired[dict[str, float]]
    # Khối 2–3 cache theo disease_id để lượt sau không gọi lại khi giả thuyết không đổi; `annotated` = khoá ô (bệnh|đoạn|nội dung|dấu hiệu|có-không) đã cho LLM đánh giá
    profiles: NotRequired[dict[str, Any]]
    chunks: NotRequired[dict[str, list[dict[str, Any]]]]
    annotated: NotRequired[list[str]]
    # "disease_id|fact_key" đã tra sách riêng cho ô đó (kể cả không ra đoạn nào), lượt sau không tra lại
    searched: NotRequired[list[str]]
    evidence: NotRequired[list[dict[str, Any]]]
    # Bảng dài (bệnh, fact, nguồn KG / chunk) → support / refute / not_mentioned; `evidence` tính ra từ đây
    evidence_links: NotRequired[list[dict[str, Any]]]
    # node_id đã hỏi bệnh nhân, không hỏi lại
    asked: NotRequired[list[str]]
    questions_asked: NotRequired[list[str]]
    rounds: NotRequired[int]
    red_flags: NotRequired[list[str]]
    decision: NotRequired[Literal["ask", "finalize", "retrieve_more", "revise"]]
    # Vòng sửa giả thuyết của reflect: kế hoạch thêm / bỏ đã kiểm căn cứ, số vòng trong lượt, bệnh đã bỏ (không thêm lại),
    # bệnh sách nhắc mà chưa là giả thuyết (gợi ý cho reflect), bệnh của đoạn retrieve_more không gắn được bệnh nào trong bảng
    revision_plan: NotRequired[dict[str, Any]]
    revisions: NotRequired[int]
    dropped: NotRequired[list[str]]
    book_candidates: NotRequired[list[dict[str, str]]]
    outside_mentions: NotRequired[list[str]]
    reflection: NotRequired[dict[str, Any]]
    finish_reason: NotRequired[
        Literal["", "urgent", "reflection_failed", "sufficient", "budget_exhausted", "conflict", "insufficient"]
    ]
    retrieval_attempts: NotRequired[int]
    question: NotRequired[QuestionCandidate]
    ranking: NotRequired[list[RankedDisease]]
    urgency: NotRequired[Literal["routine", "soon", "urgent"]]
    claims: NotRequired[list[dict[str, Any]]]


class FactPayload(TypedDict):
    slot: str
    text: str
    text_en: str
    node_id: str | None
    node_name: str | None
    source: Source
    assertion: Assertion
    confidence: float
    time: str
    provenance: list[str]
    conflict: bool


class CnnScore(TypedDict):
    label: str
    prob: float
    disease_id: str | None


class HistoryDisease(TypedDict):
    disease_id: str | None
    name: str
    time: str


class RecentDrug(TypedDict):
    drug_id: str | None
    name: str
    time: str


class AmbiguousEntity(TypedDict):
    slot: str
    text: str
    node_id: str | None
    node_name: str | None
    confidence: float


class DiseaseScore(TypedDict):
    disease_id: str
    name: str
    score: float


class QuestionCandidate(TypedDict, total=False):
    node_id: str
    text: str
    kind: Literal["conflict", "discriminate", "missing", "reflect"]
    topic: NotRequired[str]
    present_in: NotRequired[list[str]]
    absent_in: NotRequired[list[str]]


class RankedDisease(TypedDict):
    disease_id: str
    name: str
    confidence: Literal["cao", "vừa", "thấp"]
    cites: list[str]


# Phần state giữ lại giữa các lượt (`ChatState.diag`).
DIAG_KEYS = ("facts", "facts_upto", "cnn_scores", "history_diseases", "recent_drugs", "ambiguous", "hypotheses", "proposed", "hypothesis_scores", "profiles", "chunks", "annotated", "searched", "evidence", "evidence_links", "asked", "questions_asked", "rounds", "ranking", "urgency", "claims", "reflection", "finish_reason", "decision", "question", "red_flags", "retrieval_attempts", "dropped", "revisions")
