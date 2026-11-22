import asyncio
import logging
import re
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, field_validator

from app.context.agent_context import AgentContext
from app.prompt.v3.pre_diagnosis_prompts import ANNOTATE_GUIDELINE
from app.reasoning.structured_llm_calls import invoke_structured_with_retry
from app.state.v3.diagnosis import EvidenceLink, Hypothesis
from app.state.v3.facts import Fact
from app.tools.hybrid_retrieval.pipeline import rerank
from app.tools.v3.build_evidence_table import get_fact_id, get_fact_label

logger = logging.getLogger(__name__)

# Câu trích có thật trong đoạn nhưng chưa chắc nói về bệnh đang xét (đo thật: "COL7A1 causes epidermolysis bullosa pruriginosa…" được gắn
# "ủng hộ ngứa" cho một bệnh khác): chấm (tên bệnh, "dấu hiệu: câu trích") bằng reranker, dưới ngưỡng thì bỏ.
# shortcut: ngưỡng chọn tay, chưa đo trên bộ có nhãn.
RELEVANCE_MIN = 0.3
CHUNK_CHARS = 1500
# Gọi song song nhiều bệnh qua OpenRouter dễ bị giới hạn tốc độ.
# 6 = số ứng viên của một lượt (fuse_scores.TOP_K): lượt đầu đánh giá cả 6 bệnh trong một đợt thay vì 2 đợt nối tiếp
_CONCURRENCY = asyncio.Semaphore(6)
_COMMON = ("typical", "common")


class AnnotationItem(BaseModel):
    fact_index: int
    chunk_id: str
    quote: str = Field(default="", max_length=400)
    subject: Literal["this_disease", "other_disease", "comparison"] = "this_disease"
    # model đôi khi điền "unknown" (đo thật: làm hỏng parse cả lượt): nhận vào rồi coi là không phải bằng chứng
    concept: Literal["same", "broader", "narrower", "different", "unknown"] = "same"
    polarity: Literal["has", "lacks", "unknown"] = "has"
    frequency: Literal["typical", "common", "possible", "rare", "unknown"] = "unknown"
    scope: str = Field(default="", max_length=80, description="Trống nếu áp dụng chung; ghi thể / lứa tuổi / giai đoạn nếu câu bị giới hạn")

    @field_validator("concept", "polarity", "frequency", mode="before")
    @classmethod
    def coerce_unknown(cls, value: Any, info: Any) -> Any:
        # model hay điền nhầm giá trị của cột khác (đo thật: concept="lacks"); một mục sai không được làm hỏng parse cả bệnh
        allowed = cls.model_fields[info.field_name].annotation.__args__  # pyright: ignore[reportOptionalMemberAccess, reportAttributeAccessIssue]
        if value not in allowed:
            logger.warning("annotate: %s=%r không hợp lệ, coi là unknown", info.field_name, value)
            return "unknown"
        return value


class Annotations(BaseModel):
    """Bản ghi nội bộ: các khía cạnh của câu sách liên quan tới từng dữ kiện, với bệnh đang xét."""

    items: list[AnnotationItem] = Field(default_factory=lambda: list[AnnotationItem]())


def get_stance(item: AnnotationItem, assertion: str) -> Literal["support", "refute"] | None:
    """Code quyết định ủng hộ / phản bác từ các khía cạnh LLM điền; None = câu không phải bằng chứng cho cặp này."""
    if item.subject != "this_disease" or item.concept in ("different", "unknown") or item.polarity == "unknown":
        return None
    if assertion == "present":
        return "support" if item.polarity == "has" else "refute"
    if item.polarity == "lacks":
        return "support"
    # người bệnh không có một dấu hiệu mà sách nói là điển hình / hay gặp → phản bác; dấu hiệu hiếm gặp thì thiếu cũng không nói lên gì
    return "refute" if item.frequency in _COMMON else None


def get_chunk_facts(chunk: dict[str, Any], facts: list[Fact]) -> list[int]:
    """Số thứ tự (từ 1) các fact phải đối chiếu với chunk: cả hàng nếu chunk tra theo bệnh / query mơ hồ, chỉ ô nếu tra theo (bệnh, fact)."""
    if chunk.get("scope", "row") == "row":
        return list(range(1, len(facts) + 1))
    keys = set(chunk.get("fact_keys", []))
    return [i for i, f in enumerate(facts, 1) if get_fact_id(f) in keys]


# Sách OCR dùng "ƣ" (U+01A3) thay "ư"; model chép lại thành "ư" nên so nguyên văn phải đổi về cùng một ký tự.
_OCR_FIX = str.maketrans({"ƣ": "ư", "Ƣ": "Ư"})


_NON_WORD = re.compile(r"[^\w]+")


def _squash(text: str) -> str:
    # chỉ so chữ / số: model hay đổi dấu câu, gộp ô bảng hay gạch đầu dòng khi chép (đo thật: "Đau khớp." trong đoạn là "- Đau khớp")
    return " ".join(_NON_WORD.sub(" ", text.translate(_OCR_FIX)).split()).lower()


def validate_annotations(items: list[AnnotationItem], facts: list[Fact], chunks: list[dict[str, Any]], disease_id: str) -> list[EvidenceLink]:
    """Bỏ mục có chunk_id lạ, fact ngoài phạm vi của chunk hoặc quote không có nguyên văn trong đoạn (model bịa); thêm not_mentioned cho phần còn lại."""
    by_id = {str(c["chunk_id"]): c for c in chunks}
    texts = {cid: _squash(str(c.get("text") or "")) for cid, c in by_id.items()}
    links: list[EvidenceLink] = []
    touched: set[tuple[str, int]] = set()
    for item in items:
        reason = (
            "chunk_id lạ" if item.chunk_id not in texts
            else "fact ngoài phạm vi của đoạn" if item.fact_index not in get_chunk_facts(by_id[item.chunk_id], facts)
            else "quote không có trong đoạn" if not item.quote.strip() or _squash(item.quote) not in texts[item.chunk_id]
            else None
        )
        if reason:
            logger.warning("annotate_guideline: bỏ mục (%s): %s", reason, item.model_dump())
            continue
        fact = facts[item.fact_index - 1]
        stance = get_stance(item, fact.assertion)
        if stance is None:
            continue
        touched.add((item.chunk_id, item.fact_index))
        detail = {k: str(v) for k, v in item.model_dump(include={"subject", "concept", "polarity", "frequency", "scope"}).items() if v}
        links.append(EvidenceLink(disease_id=disease_id, fact_key=get_fact_id(fact), source_type="chunk", source_ref=item.chunk_id,
                                  stance=stance, quote=item.quote.strip()[:160], detail=detail))
    # ô đã đọc mà không thấy cũng ghi lại, để phân biệt "đã đọc, không nói tới" với "chưa có đoạn nào"
    for cid, chunk in by_id.items():
        for index in get_chunk_facts(chunk, facts):
            if (cid, index) not in touched:
                links.append(EvidenceLink(disease_id=disease_id, fact_key=get_fact_id(facts[index - 1]), source_type="chunk", source_ref=cid,
                                          stance="not_mentioned"))
    return links


def render_annotate_input(hyp: Hypothesis, facts: list[Fact], chunks: list[dict[str, Any]], codes: dict[str, str] | None = None) -> str:
    def scope(chunk: dict[str, Any]) -> str:
        indexes = get_chunk_facts(chunk, facts)
        return "tất cả dữ kiện" if chunk.get("scope", "row") == "row" else "chỉ dữ kiện " + ", ".join(map(str, indexes))

    fact_lines = [f"{i}. {get_fact_label(f)}{' / ' + f.text if f.text != get_fact_label(f) else ''} · {f.slot} · "
                  f"{'người bệnh CÓ' if f.assertion == 'present' else 'người bệnh KHÔNG có'}" for i, f in enumerate(facts, 1)]
    codes = codes or {}
    chunk_lines = [f"[{codes.get(str(c['chunk_id']), c['chunk_id'])}] mục: {c.get('section') or '-'} · vai trò với bệnh: {c.get('disease_role', 'unknown')} · đối chiếu: {scope(c)}\n"
                   f"{str(c.get('text') or '')[:CHUNK_CHARS]}" for c in chunks]
    return "\n".join([f"Bệnh đang xét: {hyp.name}", "", "Dữ kiện:", *fact_lines, "", "Đoạn sách:", *chunk_lines])


async def annotate_guideline(ctx: AgentContext, hyp: Hypothesis, facts: list[Fact], chunks: list[dict[str, Any]]) -> list[EvidenceLink]:
    chunks = [c for c in chunks if get_chunk_facts(c, facts)]
    if not chunks or not facts:
        return []
    # mã ngắn S1, S2… thay chunk_id thật (~45 ký tự): model phải chép mã vào từng mục, mã dài tốn token và hay chép sai
    codes = {str(c["chunk_id"]): f"S{i}" for i, c in enumerate(chunks, 1)}
    real = {code: chunk_id for chunk_id, code in codes.items()}
    async with _CONCURRENCY:
        result = await invoke_structured_with_retry(
            ctx, Annotations, [SystemMessage(content=ANNOTATE_GUIDELINE), HumanMessage(content=render_annotate_input(hyp, facts, chunks, codes))])
    # mã lạ giữ nguyên để validate_annotations loại ("chunk_id lạ") như trước
    items = [item.model_copy(update={"chunk_id": real.get(item.chunk_id.strip(" []"), item.chunk_id)}) for item in result.items]
    links = validate_annotations(items, facts, chunks, hyp.disease_id)
    # chỉ chấm lại đoạn "mentioned" (dễ là câu về bệnh khác); đoạn primary đã có aspect `subject`, còn reranker chấm kém câu tiếng Việt
    # với tên bệnh tiếng Anh (đo thật: "Cơ năng: ngứa nhẹ" của bài á vảy nến được 0.00)
    mentioned = {str(c["chunk_id"]) for c in chunks if c.get("disease_role") == "mentioned"}
    checked = await filter_by_relevance(hyp.name, [link for link in links if link.source_ref in mentioned],
                                        {get_fact_id(f): get_fact_label(f) for f in facts})
    return [link for link in links if link.source_ref not in mentioned] + checked


async def filter_by_relevance(disease_name: str, links: list[EvidenceLink], labels: dict[str, str]) -> list[EvidenceLink]:
    """Link ủng hộ / phản bác mà câu trích không liên quan tới bệnh thì hạ thành not_mentioned (đã đọc, không dùng được)."""
    scored = [link for link in links if link.stance != "not_mentioned"]
    if not scored:
        return links
    scores = await rerank(disease_name, [f"{labels.get(link.fact_key, link.fact_key)}: {link.quote}" for link in scored])
    if scores is None:
        logger.warning("annotate_guideline: reranker không dùng được, giữ %d ghi chú chưa chấm độ liên quan cho %s", len(scored), disease_name)
        return links
    low = {id(link) for link, score in zip(scored, scores, strict=True) if score < RELEVANCE_MIN}
    for link, score in zip(scored, scores, strict=True):
        if score < RELEVANCE_MIN:
            logger.warning("annotate_guideline: bỏ ghi chú ít liên quan tới %s (%.2f): %s", disease_name, score, link.quote[:80])
    return [link.model_copy(update={"stance": "not_mentioned", "quote": ""}) if id(link) in low else link for link in links]
