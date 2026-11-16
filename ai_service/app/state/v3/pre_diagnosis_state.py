from typing import Annotated, Any, Literal, NotRequired, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


# Giá trị là dict (model_dump của `facts.Fact`, `diagnosis.*`) để checkpoint Postgres serialize được; node chuyển sang model khi đọc.
class PreDiagnosisState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    facts: NotRequired[list[dict[str, Any]]]
    facts_upto: NotRequired[int]
    # Khối 0: nhãn CNN của ảnh [{label, prob, disease_id}], bệnh / thuốc từ tiền sử, mention link chưa chắc (khối 5 hỏi lại)
    cnn_scores: NotRequired[list[dict[str, Any]]]
    history_diseases: NotRequired[list[dict[str, Any]]]
    recent_drugs: NotRequired[list[dict[str, Any]]]
    ambiguous: NotRequired[list[dict[str, Any]]]
    # Ảnh của lượt này không dùng được (mờ, quá nhỏ): khối hỏi thêm nhắc gửi lại; không giữ sang lượt sau
    image_issues: NotRequired[list[str]]
    hypotheses: NotRequired[list[dict[str, Any]]]
    # bệnh LLM đề xuất ở lượt đầu có dữ kiện, giữ qua các lượt
    proposed: NotRequired[list[dict[str, Any]]]
    hypothesis_scores: NotRequired[dict[str, float]]
    # Khối 2–3 cache theo disease_id để lượt sau không gọi lại khi giả thuyết không đổi; `annotated` = chunk_id đã cho LLM đánh giá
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
    decision: NotRequired[Literal["ask", "finalize", "retrieve_more"]]
    reflection: NotRequired[dict[str, Any]]
    finish_reason: NotRequired[str]
    retrieval_attempts: NotRequired[int]
    question: NotRequired[dict[str, Any]]
    ranking: NotRequired[list[dict[str, Any]]]
    urgency: NotRequired[Literal["routine", "soon", "urgent"]]
    claims: NotRequired[list[dict[str, Any]]]


# Phần state giữ lại giữa các lượt (`ChatState.diag`).
DIAG_KEYS = ("facts", "facts_upto", "cnn_scores", "history_diseases", "recent_drugs", "ambiguous", "hypotheses", "proposed", "hypothesis_scores", "profiles", "chunks", "annotated", "searched", "evidence", "evidence_links", "asked", "questions_asked", "rounds", "ranking", "urgency", "claims", "reflection", "finish_reason", "decision", "question", "red_flags", "retrieval_attempts")
