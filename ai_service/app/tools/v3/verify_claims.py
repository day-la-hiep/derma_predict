import logging

from app.state.v3.diagnosis import Claim, EvidenceRow
from app.tools.v3.reason_cot import DiseaseReasoning, Reasoning

logger = logging.getLogger(__name__)

# shortcut: ngưỡng chọn tay, chưa đo trên bộ có nhãn.
MIN_DIRECT_KG = 2
MIN_SUPPORT_CHUNKS = 2


def get_support_chunks(row: EvidenceRow, cites: list[str] | None = None) -> set[str]:
    return {n.chunk_id for n in row.guideline if n.stance == "support" and (cites is None or n.chunk_id in cites)}


def cap_confidence(ranked: list[DiseaseReasoning], evidence: list[EvidenceRow]) -> list[DiseaseReasoning]:
    """Cao/vừa cần trích một đoạn sách ủng hộ hoặc ≥2 phenotype KG khớp trực tiếp; một mã chung (vd ngứa) không đủ."""
    rows = {r.disease_id: r for r in evidence}
    out: list[DiseaseReasoning] = []
    for item in ranked:
        row = rows[item.disease_id]
        direct = [c for c in item.cites if c in row.matched]
        if item.confidence != "thấp" and not get_support_chunks(row, item.cites) and len(direct) < MIN_DIRECT_KG:
            logger.warning("verify_claims: hạ %s từ %s xuống thấp vì không có trích sách ủng hộ và chỉ %d khớp KG trực tiếp",
                           item.disease_id, item.confidence, len(direct))
            item = item.model_copy(update={"confidence": "thấp"})
        out.append(item)
    return out


def has_enough_support(row: EvidenceRow) -> bool:
    """Đủ để kết luận: ≥2 đoạn sách ủng hộ khác nhau, hoặc 1 đoạn kèm khớp KG trực tiếp; một đoạn đơn lẻ chưa đủ."""
    chunks = get_support_chunks(row)
    return len(chunks) >= MIN_SUPPORT_CHUNKS or (len(chunks) == 1 and bool(row.matched))


def get_valid_cites(row: EvidenceRow) -> set[str]:
    return {*row.matched, *row.related_matches, *row.contradicted, *(n.chunk_id for n in row.guideline)}


def verify_claims(reasoning: Reasoning, evidence: list[EvidenceRow]) -> tuple[list[DiseaseReasoning], list[Claim]]:
    """Ý nào trích mã không có trong bảng bằng chứng của chính bệnh đó → "chưa kiểm chứng"; bệnh không còn ý kiểm chứng nào bị loại khỏi xếp hạng."""
    rows = {r.disease_id: r for r in evidence}
    kept: list[DiseaseReasoning] = []
    claims: list[Claim] = []
    for item in reasoning.per_disease:
        row = rows.get(item.disease_id)
        if row is None:
            logger.warning("verify_claims: bỏ %s vì không có trong bảng bằng chứng", item.disease_id)
            continue
        valid = get_valid_cites(row)
        cites = [c for c in item.cites if c in valid]
        if len(cites) < len(item.cites):
            logger.warning("verify_claims: %s trích mã không có trong bảng: %s", item.disease_id, sorted(set(item.cites) - valid))
        status = "verified" if cites else "unverified"
        for text in (item.summary, item.guideline_view, item.cnn_view):
            if text.strip():
                claims.append(Claim(text=f"[{item.disease_id}] {text.strip()}", cites=cites, status=status))
        if cites:
            kept.append(item.model_copy(update={"cites": cites}))
        else:
            logger.warning("verify_claims: loại %s khỏi xếp hạng vì không có ý nào kiểm chứng được", item.disease_id)
    return kept, claims
