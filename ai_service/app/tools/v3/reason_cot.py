from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.common.clinical_codes import BODY_SITE_CHOICES
from app.context.agent_context import AgentContext
from app.prompt.v3.pre_diagnosis_prompts import REASON_COT
from app.reasoning.structured_llm_calls import invoke_structured_with_retry
from app.state.v3.diagnosis import EvidenceRow, Hypothesis
from app.state.v3.facts import Fact
from app.tools.v3.build_evidence_table import render_evidence_row


class DiseaseReasoning(BaseModel):
    disease_id: str = Field(description="Mã bệnh như trong bảng (vd D1)")
    summary: str = Field(default="", max_length=600)
    guideline_view: str = Field(default="", max_length=600)
    cnn_view: str = Field(default="", max_length=400)
    confidence: Literal["cao", "vừa", "thấp"] = "thấp"
    body_site: str = ""
    cites: list[str] = Field(default_factory=lambda: list[str]())


class RetrievalQuery(BaseModel):
    query: str = Field(max_length=250, description="Cụm tiếng Anh đầy đủ nội dung cần tìm, vd 'psoriasis nail pitting'")
    disease_ids: list[str] = Field(default_factory=lambda: list[str](), max_length=3,
                                   description="Mã bệnh trong bảng để lọc đoạn sách; để trống = tìm tự do cả sách")


class ReviseAdd(BaseModel):
    name: str = Field(max_length=120, description="Tên bệnh tiếng Anh chuẩn, chưa có trong bảng")
    reason: str = Field(default="", max_length=300)
    facts: list[str] = Field(default_factory=lambda: list[str](), description="Mã dữ kiện người bệnh CÓ mà bệnh này giải thích (vd F2)")


class Reasoning(BaseModel):
    """Bản ghi nội bộ: lập luận 4 bước trên bảng bằng chứng, cho bác sĩ đọc."""

    per_disease: list[DiseaseReasoning] = Field(default_factory=lambda: list[DiseaseReasoning]())
    need_more: list[str] = Field(default_factory=lambda: list[str]())
    decision: Literal["ask", "revise", "retrieve_more", "finalize"] = "finalize"
    revise_add: list[ReviseAdd] = Field(default_factory=lambda: list[ReviseAdd](), max_length=3)
    revise_drop: list[str] = Field(default_factory=lambda: list[str](), description="Mã bệnh (D…) đã bị bằng chứng phản bác")
    evidence_status: Literal["adequate", "insufficient", "conflicting"] = "insufficient"
    decision_reason: str = Field(default="", max_length=500)
    question: str = Field(default="", max_length=250)
    retrieval_queries: list[RetrievalQuery] = Field(default_factory=lambda: list[RetrievalQuery](), max_length=2)


class ShortCodes:
    """Mã ngắn cho LLM (D1 bệnh, S1 đoạn sách, K1 node KG) thay mã thật dài; model chép mã vào output nên mã dài tốn token và hay chép sai."""

    def __init__(self) -> None:
        self.to_short: dict[str, str] = {}
        self.to_real: dict[str, str] = {}

    def get_code(self, real: str) -> str:
        if real not in self.to_short:
            prefix = "D" if real.startswith("disease:") else "K" if "/" in real else "S"
            code = f"{prefix}{sum(1 for c in self.to_short.values() if c.startswith(prefix)) + 1}"
            self.to_short[real], self.to_real[code] = code, real
        return self.to_short[real]

    def get_real(self, code: str) -> str:
        # mã lạ (model bịa / chép mã thật) giữ nguyên để verify_claims, fix_disease_ids xử lý như trước
        return self.to_real.get(code.strip(" []"), code)

    def restore(self, reasoning: Reasoning) -> Reasoning:
        per_disease = [d.model_copy(update={"disease_id": self.get_real(d.disease_id), "cites": [self.get_real(c) for c in d.cites]})
                       for d in reasoning.per_disease]
        queries = [q.model_copy(update={"disease_ids": [self.get_real(i) for i in q.disease_ids]}) for q in reasoning.retrieval_queries]
        return reasoning.model_copy(update={"per_disease": per_disease, "retrieval_queries": queries,
                                            "revise_drop": [self.get_real(c) for c in reasoning.revise_drop]})


def get_fact_code(index: int) -> str:
    # mã dữ kiện cho revise_add.facts: F1 = dữ kiện đầu tiên trong danh sách gửi model
    return f"F{index + 1}"


def build_reason_input(facts: list[Fact], hypotheses: list[Hypothesis], evidence: list[EvidenceRow], cnn: list[dict[str, Any]],
                       codes: ShortCodes | None = None, candidates: list[str] | None = None) -> str:
    by_id = {h.disease_id: h for h in hypotheses}
    fact_lines = [f"- [{get_fact_code(i)}] {f.slot}: {f.text}{' / ' + f.text_en if f.text_en else ''} ({f.assertion}, {f.source})" for i, f in enumerate(facts)]
    alias = codes.get_code if codes else None
    rows = [render_evidence_row(r, by_id[r.disease_id], with_ids=True, alias=alias) for r in evidence if r.disease_id in by_id]
    cnn_line = ", ".join(f"{c['label']} {c['prob']:.0%}" for c in cnn[:3]) or "(không có ảnh)"
    lines = ["Dữ kiện:", *fact_lines, "", "Bảng bằng chứng:", *rows, "", f"CNN: {cnn_line}"]
    if candidates:
        # bệnh được nhắc trong chính các đoạn sách đã tìm (thường là mục chẩn đoán phân biệt): gợi ý có căn cứ cho revise_add
        lines += ["", f"Bệnh sách nhắc tới nhưng chưa có trong bảng: {', '.join(candidates)}"]
    return "\n".join(lines)


async def reason_cot(ctx: AgentContext, facts: list[Fact], hypotheses: list[Hypothesis], evidence: list[EvidenceRow], cnn: list[dict[str, Any]],
                     retry_hint: str = "", decision_context: str = "", candidates: list[str] | None = None) -> Reasoning:
    system = REASON_COT.format(body_sites=BODY_SITE_CHOICES) + (f"\n\n{retry_hint}" if retry_hint else "")
    codes = ShortCodes()
    body = build_reason_input(facts, hypotheses, evidence, cnn, codes, candidates) + "\n\nĐiều phối lượt:\n" + decision_context
    # temperature 0: cùng dữ kiện thì cùng đánh giá (đo thật: 7 facts không đổi mà lượt này insufficient, lượt sau sufficient)
    result = await invoke_structured_with_retry(ctx, Reasoning, [SystemMessage(content=system), HumanMessage(content=body)], temperature=0)
    return codes.restore(result)
