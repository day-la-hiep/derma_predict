from typing import Literal

from pydantic import BaseModel


class Hypothesis(BaseModel):
    disease_id: str
    name: str
    score: float
    # Điểm từng nguồn trước khi gộp: kg, cnn, rag, history
    signals: dict[str, float] = {}


class GuidelineNote(BaseModel):
    fact: str
    stance: Literal["support", "refute", "irrelevant"]
    chunk_id: str
    quote: str = ""


class EvidenceLink(BaseModel):
    """Một dòng bảng dài (bệnh, fact, nguồn) → quan hệ; ô ma trận và EvidenceRow đều tính ra từ danh sách này."""

    disease_id: str
    fact_key: str
    source_type: Literal["kg", "chunk"]
    # kg: node phenotype trong disease profile; chunk: chunk_id
    source_ref: str
    stance: Literal["support", "refute", "not_mentioned"]
    # chunk: câu nguyên văn; kg: tên phenotype
    quote: str = ""
    # kg: match (direct / parent_child / text), polarity (+ / -); chunk: các aspect LLM điền (subject, frequency, scope…)
    detail: dict[str, str] = {}


KgState = Literal["match", "related", "contradict", "none", "n/a"]
# none: có đoạn sách của bệnh nhưng không đoạn nào nói tới; not_found: đã tra riêng cho ô này mà không ra đoạn nào
BookState = Literal["support", "refute", "mixed", "none", "not_found"]
Verdict = Literal["consistent", "inconsistent", "sources_disagree", "unexplained"]


class FactCheck(BaseModel):
    """Một ô (bệnh, fact): gộp mọi link của fact đó từ KG và sách."""

    fact_key: str
    fact: str
    node_id: str | None = None
    slot: str
    assertion: str
    kg: KgState = "none"
    kg_ref: str | None = None
    book: BookState = "none"
    book_refs: list[GuidelineNote] = []
    verdict: Verdict = "unexplained"


class EvidenceRow(BaseModel):
    disease_id: str
    matched: list[str] = []
    related_matches: dict[str, str] = {}
    missing: list[str] = []
    contradicted: list[str] = []
    unexplained: list[str] = []
    guideline: list[GuidelineNote] = []
    source_conflicts: list[str] = []
    # matched / missing / contradicted là node_id; tên để hiển thị và đưa vào prompt
    names: dict[str, str] = {}
    cells: list[FactCheck] = []
    # Cột này có nhiều hay ít dữ liệu, để reflect không coi chỗ trống là phản bác: kg_phenotypes, chunks, chunks_used
    coverage: dict[str, int] = {}


class Claim(BaseModel):
    text: str
    cites: list[str] = []
    status: Literal["verified", "unverified"] = "unverified"
