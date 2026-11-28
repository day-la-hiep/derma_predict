import hashlib
import re
from collections import defaultdict
from typing import Any

from derma_shared.core_prediction import (
    BookEvidence, CorePrediction, DiseaseCandidate, ExpandDiseasesInput, GraphDiseaseProfile,
    MatchedComponent, PatientComponent, PatientPresentation, PresentationMatch, ResolveValuesInput, ResolvedValue, ResolvedValues,
)
from derma_shared.disease_concepts import exact_key, normalize_name

from app.infra.neo4j_client import Neo4jClient

_ROLES = ("LESION", "COLOR", "SITE", "DISTRIBUTION", "WITH_SYMPTOM", "CONFIGURATION")
_ANCHORS = {"LESION", "WITH_SYMPTOM"}
# Nhãn node giá trị của từng vai trò trong graph business; dùng để tra cả node chưa có cạnh tri thức
_VALUE_LABELS = {"LESION": "Lesion", "COLOR": "Color", "SITE": "BodySite", "DISTRIBUTION": "Distribution",
                 "WITH_SYMPTOM": "Symptom", "CONFIGURATION": "Configuration"}

# graph business lưu chứng cứ ngay trên cạnh: ba mảng song song sach / trang_goc / doan_trich
_EVIDENCE = "[i IN range(0, size(coalesce({rel}.doan_trich, [])) - 1) | {{title: {rel}.sach[i], page: {rel}.trang_goc[i], quote: {rel}.doan_trich[i]}}]"
_PRESENT = "coalesce({rel}.polarity, 'present') = 'present'"


_NON_WORD = re.compile(r"[^\w]+")
_OCR_FIX = str.maketrans({"ƣ": "ư", "Ƣ": "Ư"})


def squash(text: str) -> str:
    # So nguyên văn câu trích với chunk: bỏ dấu câu, khoảng trắng và lỗi OCR "ƣ" của sách (cùng cách với label bên AI)
    return " ".join(_NON_WORD.sub(" ", text.translate(_OCR_FIX)).split()).lower()


async def get_quotes_for_names(neo: Neo4jClient, names: list[str], limit: int) -> list[str]:
    """Tên thực thể (Việt/Anh) → node graph cùng tên/đồng nghĩa → đoạn trích trên các cạnh tri thức chạm node đó, nhiều node chung trước."""
    wanted = {normalize_name(n) for n in names if n and n.strip()}
    if not wanted:
        return []
    nodes = await neo.run(
        "MATCH (n) WHERE any(l IN labels(n) WHERE l STARTS WITH 'graph') "
        "RETURN n.id AS id, [n.name, n.name_en] + coalesce(n.synonyms, []) AS names"
    )
    ids = [r["id"] for r in nodes if any(x and normalize_name(x) in wanted for x in r["names"])]
    if not ids:
        return []
    rows = await neo.run(
        """
        MATCH (n)-[r]-(m) WHERE n.id IN $ids AND r.doan_trich IS NOT NULL AND any(l IN labels(m) WHERE l STARTS WITH 'graph')
        UNWIND r.doan_trich AS quote
        RETURN quote, count(DISTINCT n) AS weight ORDER BY weight DESC, quote LIMIT $lim
        """,
        ids=ids, lim=limit,
    )
    return [r["quote"] for r in rows]


def find_quote_chunks(quotes: list[str], hits: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Mỗi câu trích lấy chunk đầu tiên trong kết quả tra của nó chứa nguyên văn câu đó; câu nằm vắt qua hai chunk thì bỏ."""
    found: dict[str, dict[str, Any]] = {}
    for quote, payloads in zip(quotes, hits, strict=True):
        key = squash(quote)
        chunk = next((p for p in payloads if key and key in squash(str(p.get("text") or ""))), None)
        if chunk is not None:
            found.setdefault(str(chunk.get("chunk_id")), chunk)
    return list(found.values())


def get_evidence_id(item: dict[str, Any]) -> str:
    # Chứng cứ không có id riêng trong graph business: băm (sách, trang, đoạn trích) để hai cạnh cùng trích một đoạn so được với nhau
    return "ev:" + hashlib.sha1(f"{item['title']}|{item['page']}|{item['quote']}".encode()).hexdigest()[:16]


def to_book_evidence(item: dict[str, Any]) -> BookEvidence:
    return BookEvidence(id=get_evidence_id(item), document_id=item["title"], title=item["title"], original_page=item["page"], quote=item["quote"])


def _is_valid(item: dict[str, Any]) -> bool:
    return bool(item.get("title")) and bool(item.get("quote")) and (item.get("page") or 0) > 0


async def match_presentations(neo: Neo4jClient, presentations: list[PatientPresentation]) -> CorePrediction:
    if not presentations:
        return CorePrediction(candidates=[])
    rows = await neo.run(
        f"""
        MATCH (d:Disease)-[h:HAS_PRESENTATION]->(p:Presentation)
        WHERE coalesce(d.disease_kind, 'disease') = 'disease' AND {_PRESENT.format(rel="h")}
        MATCH (p)-[r]->(n)
        WHERE type(r) IN $roles AND {_PRESENT.format(rel="r")}
        WITH d, h, p, collect({{role: type(r), id: n.id, name: n.name,
             names: [n.name, n.name_en] + coalesce(n.synonyms, []), evidence: {_EVIDENCE.format(rel="r")}}}) AS components
        RETURN d.id AS disease_id, d.name AS name, p.id AS presentation_id, p.name AS presentation_name,
               EXISTS {{ MATCH (p)-[:IN_CONTEXT]->() }} AS contextual, components, {_EVIDENCE.format(rel="h")} AS evidence
        ORDER BY disease_id, presentation_id
        """,
        roles=list(_ROLES),
    )
    for row in rows:
        for c in row["components"]:
            c["evidence_ids"] = [get_evidence_id(e) for e in c["evidence"]]
    index = _build_index(c for row in rows for c in row["components"])
    # Vị trí người bệnh cụ thể hơn sách (lòng bàn tay so với "bàn tay") vẫn khớp nhờ cây PART_OF của graph
    ancestors = {r["id"]: r["ancestors"] for r in await neo.run(
        "MATCH (s:BodySite)-[:PART_OF*1..]->(a:BodySite) RETURN s.id AS id, collect(DISTINCT a.id) AS ancestors")}

    candidates: dict[str, DiseaseCandidate] = {}
    for presentation in presentations:
        resolved = [(fact, _resolve(fact, index, ancestors)) for fact in presentation.components]
        for row in rows:
            for evidence in row["evidence"]:
                if not _is_valid(evidence):
                    continue
                match = _match(presentation.presentation_id, resolved, row, to_book_evidence(evidence))
                if match is None:
                    continue
                candidate = DiseaseCandidate(disease_id=row["disease_id"], name=row["name"], match=match)
                prior = candidates.get(candidate.disease_id)
                if prior is None or _rank(candidate) < _rank(prior):
                    candidates[candidate.disease_id] = candidate
    return CorePrediction(candidates=sorted(candidates.values(), key=_rank)[:3])


def _build_index(components: Any) -> dict[tuple[str, str], set[str]]:
    index: dict[tuple[str, str], set[str]] = defaultdict(set)
    for component in components:
        for name in component["names"]:
            if name:
                index[component["role"], normalize_name(name)].add(component["id"])
                index[component["role"], "=" + exact_key(name)].add(component["id"])
    return index


def _lookup(role: str, texts: tuple[str, ...], index: dict[tuple[str, str], set[str]]) -> str | None:
    # Ưu tiên lời người bệnh nếu cụm tiếng Việt đã có trong value set; khớp nhiều node thì không đoán.
    # Khớp nguyên dấu trước: khoá bỏ dấu gộp "mông" với "móng".
    for name in texts:
        if matches := index.get((role, "=" + exact_key(name))) or index.get((role, normalize_name(name))):
            return next(iter(matches)) if len(matches) == 1 else None
    return None


async def resolve_values(neo: Neo4jClient, body: ResolveValuesInput) -> ResolvedValues:
    """Chữ người bệnh → node giá trị graph theo vai trò; tra toàn bộ node cùng nhãn, kể cả node chưa có cạnh tri thức."""
    rows = await neo.run(
        """
        UNWIND $labels AS pair
        MATCH (n) WHERE pair.label IN labels(n)
        RETURN pair.role AS role, n.id AS id, n.name AS name, [n.name, n.name_en] + coalesce(n.synonyms, []) AS names
        """,
        labels=[{"role": role, "label": label} for role, label in _VALUE_LABELS.items()],
    )
    index = _build_index(rows)
    names = {row["id"]: row["name"] for row in rows}
    items: list[ResolvedValue] = []
    for q in body.items:
        graph_id = _lookup(q.role, (q.text, q.text_en), index)
        items.append(ResolvedValue(role=q.role, text=q.text, graph_id=graph_id, name=names.get(graph_id or "")))
    return ResolvedValues(items=items)


async def list_vocabulary(neo: Neo4jClient) -> dict[str, list[dict[str, Any]]]:
    """Giá trị graph theo vai trò (kèm vị trí cha theo PART_OF) để prompt trích dữ kiện bám đúng schema graph."""
    rows = await neo.run(
        """
        UNWIND $labels AS pair
        MATCH (n) WHERE pair.label IN labels(n) AND coalesce(n.status, '') <> 'deprecated'
        OPTIONAL MATCH (n)-[:PART_OF]->(parent)
        RETURN pair.role AS role, n.id AS id, n.name AS name, coalesce(n.synonyms, []) AS synonyms, parent.name AS parent
        ORDER BY role, n.name
        """,
        labels=[{"role": role, "label": label} for role, label in _VALUE_LABELS.items()],
    )
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        out[row["role"]].append({"id": row["id"], "name": row["name"], "synonyms": row["synonyms"], "parent": row["parent"]})
    return dict(out)


def _resolve(fact: PatientComponent, index: dict[tuple[str, str], set[str]], ancestors: dict[str, list[str]] | None = None) -> str | None:
    # Node đã chuẩn hoá ở intake thì dùng thẳng nếu còn trong graph (vị trí: hoặc vị trí cha gần nhất có trong graph); không thì tra chữ như cũ.
    known = {i for (role, _), ids in index.items() if role == fact.role for i in ids}
    if fact.graph_id:
        for graph_id in [fact.graph_id, *(ancestors or {}).get(fact.graph_id, [])]:
            if graph_id in known:
                return graph_id
    return _lookup(fact.role, (fact.text, fact.text_en), index)


def _match(
    patient_id: str, facts: list[tuple[PatientComponent, str | None]], row: dict[str, Any], evidence: BookEvidence,
) -> PresentationMatch | None:
    components = {(c["role"], c["id"]) for c in row["components"]}
    supported = {(c["role"], c["id"]) for c in row["components"] if evidence.id in c["evidence_ids"]}
    positives = {(f.role, ident) for f, ident in facts if f.present and (f.role, ident) in supported}
    negatives = {(f.role, ident) for f, ident in facts if not f.present and (f.role, ident) in components}
    if negatives or not any(role in _ANCHORS for role, _ in positives):
        return None
    # SITE có thể liệt kê các vị trí thay thế nhau. Chưa đánh giá ngữ cảnh thì chỉ trả mức khớp một phần.
    missing = components - positives
    missing_site = any(role == "SITE" for role, _ in missing) and not any(role == "SITE" for role, _ in positives)
    complete = not row["contextual"] and not missing_site and not any(role != "SITE" for role, _ in missing)
    return PresentationMatch(
        patient_presentation_id=patient_id, graph_presentation_id=row["presentation_id"],
        graph_presentation_name=row["presentation_name"], coverage="complete" if complete else "partial",
        missing=sorted({
            c["name"] for c in row["components"]
            if (c["role"], c["id"]) in missing and (c["role"] != "SITE" or missing_site)
        }),
        contextual=row["contextual"],
        matched=[
            MatchedComponent(**{**f.model_dump(), "graph_id": ident})
            for f, ident in facts if ident is not None and f.present and (f.role, ident) in positives
        ],
        evidence=evidence,
    )


def _rank(candidate: DiseaseCandidate) -> tuple[int, bool, str, str]:
    match = candidate.match
    unique = {(fact.role, fact.graph_id) for fact in match.matched}
    # số dữ kiện khớp trước: mẫu một thành phần ("ngứa") khớp trọn không được đẩy bệnh khớp nhiều dữ kiện ra khỏi top 3
    return -len(unique), match.coverage != "complete", candidate.disease_id, match.evidence.id


async def expand_diseases(neo: Neo4jClient, body: ExpandDiseasesInput) -> list[GraphDiseaseProfile]:
    # Mở 1 bước quanh bệnh: mọi mẫu biểu hiện kèm thành phần và đoạn sách, làm nền cho bước suy luận.
    rows = await neo.run(
        f"""
        MATCH (d:Disease)-[h:HAS_PRESENTATION]->(p:Presentation)
        WHERE d.id IN $disease_ids AND {_PRESENT.format(rel="h")}
        OPTIONAL MATCH (p)-[r]->(n)
        WHERE type(r) IN $roles AND {_PRESENT.format(rel="r")}
        WITH d, h, p, collect(DISTINCT CASE WHEN n IS NULL THEN NULL ELSE {{role: type(r), graph_id: n.id, name: n.name}} END) AS components,
             EXISTS {{ MATCH (p)-[:IN_CONTEXT]->() }} AS contextual
        ORDER BY d.id, p.id
        WITH d, collect({{presentation_id: p.id, name: p.name, contextual: contextual, components: components,
                         evidence: {_EVIDENCE.format(rel="h")}}}) AS presentations
        RETURN d.id AS disease_id, d.name AS name, presentations
        """,
        disease_ids=body.disease_ids, roles=list(_ROLES),
    )
    for row in rows:
        for presentation in row["presentations"]:
            presentation["evidence"] = [to_book_evidence(e) for e in presentation["evidence"] if _is_valid(e)]
    return [GraphDiseaseProfile.model_validate(row) for row in rows]


async def resolve_diseases(neo: Neo4jClient, names: list[str]) -> dict[str, str]:
    """Tên chẩn đoán bác sĩ/CNN → Disease.id; khớp nhiều bệnh thì không đoán."""
    rows = await neo.run("MATCH (d:Disease) RETURN d.id AS id, [d.name, d.name_en] + coalesce(d.synonyms, []) AS names")
    index: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        for name in row["names"]:
            if name:
                index[normalize_name(name)].add(row["id"])
    found = {name: index.get(normalize_name(name), set()) for name in names if name}
    return {name: next(iter(ids)) for name, ids in found.items() if len(ids) == 1}


async def find_diseases_by_names(neo: Neo4jClient, names: list[str], limit: int) -> list[dict[str, Any]]:
    """Tên triệu chứng/hình thái của ca → bệnh trong graph có biểu hiện hoặc dấu hiệu cùng tên, bệnh khớp nhiều tên trước."""
    wanted = {normalize_name(n) for n in names if n and n.strip()}
    rows = await neo.run(
        """
        MATCH (d:Disease)-[h]->(x) WHERE type(h) IN ['HAS_CLINICAL_SIGN', 'HAS_SYSTEMIC_FINDING'] AND coalesce(h.polarity, 'present') = 'present'
        RETURN d.id AS id, d.name AS disease, x.name AS value, [x.name, x.name_en] + coalesce(x.synonyms, []) AS names
        UNION
        MATCH (d:Disease)-[h:HAS_PRESENTATION]->(:Presentation)-[r:LESION|WITH_SYMPTOM]->(x)
        WHERE coalesce(h.polarity, 'present') = 'present'
        RETURN d.id AS id, d.name AS disease, x.name AS value, [x.name, x.name_en] + coalesce(x.synonyms, []) AS names
        """
    )
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    for r in rows:
        if any(n and normalize_name(n) in wanted for n in r["names"]):
            found[r["id"], r["disease"]].add(r["value"])
    ranked = sorted(found.items(), key=lambda kv: (-len(kv[1]), kv[0][1]))
    return [{"disease_id": ident, "name": name, "matched": sorted(values)} for (ident, name), values in ranked[:limit]]
