import re
from collections.abc import Callable, Iterable
from typing import Any

from app.state.v3.diagnosis import BookState, EvidenceLink, EvidenceRow, FactCheck, GuidelineNote, Hypothesis, KgState, Verdict
from app.state.v3.facts import Fact, get_fact_key

MISSING_KEEP = 5
# Slot đối chiếu ở bảng; tiền sử gia đình, thuốc, bệnh đã dùng ở hypothesize / red flag nên không đưa vào (tránh câu "khác hẳn vảy nến" thành ủng hộ)
EVIDENCE_SLOTS = ("symptom", "morphology", "color", "scale", "distribution", "location", "duration")
# KG không có node cho vị trí / thời gian: chỉ đối chiếu bằng sách
KG_SLOTS = ("symptom", "morphology", "color", "scale", "distribution")
_NON_WORD = re.compile(r"[^\w\s]")


def _norm(text: str) -> str:
    return " ".join(_NON_WORD.sub(" ", text.lower()).split())


def _text_match(fact: Fact, phenotype_name: str) -> bool:
    a, b = _norm(fact.text_en), _norm(phenotype_name)
    return bool(a) and bool(b) and (a in b or b in a)


def get_fact_id(fact: Fact) -> str:
    slot, key = get_fact_key(fact)
    return f"{slot}:{key}"


def get_fact_label(fact: Fact) -> str:
    return fact.node_name or fact.text


def get_evidence_facts(facts: list[Fact]) -> list[Fact]:
    """Fact đưa vào bảng: lời kể / ảnh của hội thoại này (không lấy history), mỗi khoá một fact, ưu tiên lời kể."""
    out: dict[str, Fact] = {}
    for fact in facts:
        if fact.source == "history" or fact.slot not in EVIDENCE_SLOTS or fact.assertion not in ("present", "absent"):
            continue
        key = get_fact_id(fact)
        if key not in out or fact.source == "text":
            out[key] = fact
    return list(out.values())


def find_profile_match(fact: Fact, positive: dict[str, Any]) -> tuple[str | None, str]:
    """Phân biệt khớp node trực tiếp với khớp qua cha/con hoặc tên chữ để reflect cân nhắc."""
    if fact.node_id in positive:
        return fact.node_id, "direct"
    if fact.node_id and fact.node_id.startswith("effect/phenotype:"):
        raw = fact.node_id.split(":", 1)[1]
        for key, p in positive.items():
            if raw in p.get("parents", []) or raw in p.get("children", []):
                return key, "parent_child"
        return None, ""
    if not fact.node_id:
        for key, p in positive.items():
            if _text_match(fact, p["name"]):
                return key, "text"
    return None, ""


def split_profile(profile: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """positive / negative theo node_id, bỏ phenotype KG ghi cả hai chiều (xung đột nguồn, không phải bằng chứng)."""
    positive = {f"effect/phenotype:{p['id']}": p for p in profile.get("positive", [])}
    negative = {f"effect/phenotype:{p['id']}": p for p in profile.get("negative", [])}
    conflicts = sorted(positive.keys() & negative.keys())
    return ({k: v for k, v in positive.items() if k not in conflicts}, {k: v for k, v in negative.items() if k not in conflicts}, conflicts)


def build_kg_links(facts: list[Fact], profiles: dict[str, Any], hypotheses: list[Hypothesis]) -> list[EvidenceLink]:
    """Chỉ sinh link khi fact chạm phenotype của bệnh; phenotype không chạm fact nào không thành dòng (làm ứng viên câu hỏi)."""
    links: list[EvidenceLink] = []
    for hyp in hypotheses:
        positive, negative, _ = split_profile(profiles.get(hyp.disease_id) or {})
        for fact in facts:
            if fact.slot not in KG_SLOTS:
                continue
            key = get_fact_id(fact)
            if fact.assertion == "present":
                hit, match_type = find_profile_match(fact, positive)
                if hit:
                    links.append(EvidenceLink(disease_id=hyp.disease_id, fact_key=key, source_type="kg", source_ref=hit, stance="support",
                                              quote=str(positive[hit]["name"]), detail={"match": match_type, "polarity": "+"}))
                if fact.node_id in negative:
                    links.append(EvidenceLink(disease_id=hyp.disease_id, fact_key=key, source_type="kg", source_ref=fact.node_id, stance="refute",
                                              quote=str(negative[fact.node_id]["name"]), detail={"match": "direct", "polarity": "-"}))
            elif fact.node_id in positive:
                links.append(EvidenceLink(disease_id=hyp.disease_id, fact_key=key, source_type="kg", source_ref=fact.node_id, stance="refute",
                                          quote=str(positive[fact.node_id]["name"]), detail={"match": "direct", "polarity": "+"}))
    return links


def get_verdict(kg: KgState, book: BookState) -> Verdict:
    kg_support = kg in ("match", "related")
    if kg == "contradict":
        return "sources_disagree" if book in ("support", "mixed") else "inconsistent"
    if kg_support:
        return "sources_disagree" if book in ("refute", "mixed") else "consistent"
    if book == "support":
        return "consistent"
    if book == "refute":
        return "inconsistent"
    return "sources_disagree" if book == "mixed" else "unexplained"


def build_fact_check(fact: Fact, links: list[EvidenceLink], cell_chunks: int, searched: bool) -> FactCheck:
    kg_links = [link for link in links if link.source_type == "kg"]
    refute_kg = next((link for link in kg_links if link.stance == "refute"), None)
    support_kg = next((link for link in kg_links if link.stance == "support"), None)
    kg: KgState
    book: BookState
    if refute_kg:
        kg, kg_ref = "contradict", refute_kg.source_ref
    elif support_kg:
        kg, kg_ref = ("match" if support_kg.detail.get("match") == "direct" else "related"), support_kg.source_ref
    else:
        kg, kg_ref = ("none" if fact.slot in KG_SLOTS else "n/a"), None
    refs = [GuidelineNote(fact=get_fact_label(fact), stance=link.stance, chunk_id=link.source_ref, quote=link.quote)
            for link in links if link.source_type == "chunk" and link.stance in ("support", "refute")]
    stances = {ref.stance for ref in refs}
    if stances == {"support", "refute"}:
        book = "mixed"
    elif "support" in stances:
        book = "support"
    elif "refute" in stances:
        book = "refute"
    else:
        book = "not_found" if searched and cell_chunks == 0 else "none"
    return FactCheck(fact_key=get_fact_id(fact), fact=get_fact_label(fact), node_id=fact.node_id, slot=fact.slot, assertion=fact.assertion,
                     kg=kg, kg_ref=kg_ref, book=book, book_refs=refs, verdict=get_verdict(kg, book))


def build_evidence_rows(facts: list[Fact], profiles: dict[str, Any], hypotheses: list[Hypothesis], asked: list[str], links: list[EvidenceLink],
                        chunks: dict[str, list[dict[str, Any]]] | None = None, searched: Iterable[str] = ()) -> list[EvidenceRow]:
    """Mỗi bệnh một hàng, tính từ bảng dài `links`; các trường cũ (matched, guideline…) giữ để verify_claims / write_report dùng tiếp."""
    evidence_facts = get_evidence_facts(facts)
    chunks = chunks or {}
    searched_set = set(searched)
    known = {f.node_id for f in facts if f.node_id}
    asked_set = set(asked)
    rows: list[EvidenceRow] = []
    for hyp in hypotheses:
        profile = profiles.get(hyp.disease_id) or {}
        positive, negative, conflicts = split_profile(profile)
        names = {f"effect/phenotype:{p['id']}": str(p["name"]) for p in [*profile.get("positive", []), *profile.get("negative", [])]}
        own = [link for link in links if link.disease_id == hyp.disease_id]
        disease_chunks = chunks.get(hyp.disease_id, [])
        cells = [
            build_fact_check(
                fact, [link for link in own if link.fact_key == get_fact_id(fact)],
                sum(get_fact_id(fact) in c.get("fact_keys", []) for c in disease_chunks), f"{hyp.disease_id}|{get_fact_id(fact)}" in searched_set,
            )
            for fact in evidence_facts
        ]
        kg_support = [link for link in own if link.source_type == "kg" and link.stance == "support"]
        matched = sorted({link.source_ref for link in kg_support if link.detail.get("match") == "direct"})
        related = {link.source_ref: link.detail.get("match", "") for link in kg_support if link.source_ref not in matched}
        contradicted = list(dict.fromkeys(link.source_ref for link in own if link.source_type == "kg" and link.stance == "refute"))
        observed = set(matched) | set(related)
        # "thiếu" = dấu hiệu nên hỏi tiếp: chỉ phenotype người bệnh tự trả lời được (profile cũ chưa có cờ `askable` thì coi là hỏi được)
        missing = sorted((k for k in positive if k not in observed and k not in known and k not in asked_set and positive[k].get("askable", True)),
                         key=lambda k: float(positive[k]["weight"]), reverse=True)[:MISSING_KEEP]
        guideline = [ref for cell in cells for ref in cell.book_refs]
        used = {link.source_ref for link in own if link.source_type == "chunk" and link.stance != "not_mentioned"}
        rows.append(EvidenceRow(
            disease_id=hyp.disease_id, matched=matched, related_matches=related, missing=missing, contradicted=contradicted,
            unexplained=[cell.fact for cell in cells if cell.verdict == "unexplained" and cell.assertion == "present"],
            guideline=guideline, source_conflicts=conflicts, names=names, cells=cells,
            coverage={"kg_phenotypes": len(profile.get("positive", [])), "chunks": len(disease_chunks), "chunks_used": len(used)},
        ))
    return rows


def build_evidence_table(facts: list[Fact], profiles: dict[str, Any], hypotheses: list[Hypothesis], asked: list[str],
                         chunk_links: list[EvidenceLink] | None = None, chunks: dict[str, list[dict[str, Any]]] | None = None,
                         searched: Iterable[str] = ()) -> list[EvidenceRow]:
    kg_links = build_kg_links(get_evidence_facts(facts), profiles, hypotheses)
    return build_evidence_rows(facts, profiles, hypotheses, asked, [*kg_links, *(chunk_links or [])], chunks, searched)


_VERDICT_TEXT = {"consistent": "khớp", "inconsistent": "mâu thuẫn", "sources_disagree": "hai nguồn lệch", "unexplained": "chưa giải thích"}
_KG_TEXT = {"match": "KG khớp", "related": "KG khớp gần", "contradict": "KG phản bác", "none": "KG không nói tới", "n/a": "KG không có loại này"}
_BOOK_TEXT = {"support": "Sách ủng hộ", "refute": "Sách phản bác", "mixed": "Sách vừa ủng hộ vừa phản bác", "none": "Sách không nói tới",
              "not_found": "Sách: đã tra riêng, không thấy"}


def render_evidence_row(row: EvidenceRow, hyp: Hypothesis, with_ids: bool = False, alias: Callable[[str], str] | None = None) -> str:
    """Mỗi fact một dòng ghép KG + sách; `with_ids`: kèm mã trong ngoặc vuông để LLM trích dẫn được; `alias`: đổi mã thật sang mã ngắn."""
    short = alias or (lambda code: code)

    def ref(code: str | None, label: str = "") -> str:
        return f"{label} [{short(code)}]".strip() if code and with_ids else label

    def names(ids: list[str]) -> str:
        return ", ".join(ref(i, row.names.get(i, i)) for i in ids) or "—"

    cov = row.coverage
    lines = [f"[{hyp.name} | {short(hyp.disease_id)}]  nguồn: KG {cov.get('kg_phenotypes', 0)} phenotype · sách {cov.get('chunks', 0)} đoạn "
             f"({cov.get('chunks_used', 0)} đoạn có liên quan)"]
    for cell in row.cells:
        kg = _KG_TEXT[cell.kg] + (f" {ref(cell.kg_ref, row.names.get(cell.kg_ref or '', ''))}" if cell.kg_ref else "")
        book = _BOOK_TEXT[cell.book]
        quotes = [f"{ref(n.chunk_id)}{' (phản bác)' if n.stance == 'refute' and cell.book == 'mixed' else ''} \"{n.quote}\"".strip()
                  for n in cell.book_refs[:2]]
        absent = " (người bệnh nói KHÔNG có)" if cell.assertion == "absent" else ""
        # chỉ in mã trích dẫn được (node KG đã khớp, chunk_id); mã node của fact không thuộc bảng của bệnh, chép vào cites sẽ bị verify_claims loại
        lines.append(f" - {_VERDICT_TEXT[cell.verdict]}: {cell.fact}{absent} · {kg} · {book}" + (" " + " ".join(quotes) if quotes else ""))
    lines.append(f" Gợi ý hỏi thêm (KG): {names(row.missing)}")
    if row.source_conflicts:
        lines.append(f" Nguồn KG trái dấu: {names(row.source_conflicts)}")
    return "\n".join(lines)
