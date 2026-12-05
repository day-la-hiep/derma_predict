import hashlib
import math
import re
from collections import defaultdict
from typing import Any

from derma_shared.core_prediction import (
    BookEvidence, CorePrediction, DiseaseCandidate, ExpandDiseasesInput, GraphDiseaseProfile,
    MatchedComponent, PatientComponent, PatientPresentation, PresentationMatch, ResolveValuesInput, ResolvedValue, ResolvedValues,
)
from derma_shared.disease_concepts import exact_key, normalize_name

from app.infra.neo4j_client import Neo4jClient

# Quan hệ thành phần của Presentation trong graph v2
_RELATIONS = ("LESION", "DESCRIPTOR", "SITE", "WITH_SYMPTOM")
_ANCHORS = {"LESION", "WITH_SYMPTOM"}
# Graph v2 gộp màu / hình dạng / phân bố vào Descriptor; aspect của value cho biết vai trò bên lời kể.
# Aspect khác (bề mặt, bờ, độ sâu…) người bệnh không kể theo vai trò riêng nên không dùng khi so khớp.
_ASPECT_ROLES = {"màu": "COLOR", "hình dạng": "CONFIGURATION", "phân bố": "DISTRIBUTION"}
# Vai trò thành phần của cạnh graph: DESCRIPTOR đổi theo aspect của node đích
_ROLE_OF = "CASE WHEN type(r) = 'DESCRIPTOR' THEN $aspect_roles[n.aspect] ELSE type(r) END"
_ROLE_FILTER = "type(r) IN $relations AND (type(r) <> 'DESCRIPTOR' OR n.aspect IN keys($aspect_roles))"
# Nhãn (và aspect) node giá trị của từng vai trò; dùng để tra cả node chưa có cạnh tri thức
_VALUE_LABELS = [{"role": "LESION", "label": "Lesion", "aspect": None}, {"role": "SITE", "label": "BodySite", "aspect": None},
                 {"role": "WITH_SYMPTOM", "label": "Symptom", "aspect": None},
                 *({"role": role, "label": "Descriptor", "aspect": aspect} for aspect, role in _ASPECT_ROLES.items())]

# graph business lưu chứng cứ ngay trên cạnh: ba mảng song song sach / trang_goc / doan_trich
_EVIDENCE = "[i IN range(0, size(coalesce({rel}.doan_trich, [])) - 1) | {{title: {rel}.sach[i], page: {rel}.trang_goc[i], quote: {rel}.doan_trich[i]}}]"
_PRESENT = "coalesce({rel}.polarity, 'present') = 'present'"


_NON_WORD = re.compile(r"[^\w]+")
_OCR_FIX = str.maketrans({"ƣ": "ư", "Ƣ": "Ư"})


def squash(text: str) -> str:
    # So nguyên văn câu trích với chunk: bỏ dấu câu, khoảng trắng và lỗi OCR "ƣ" của sách (cùng cách với label bên AI)
    fixed = text.translate(_OCR_FIX)
    words = _NON_WORD.sub(" ", fixed).split()
    return " ".join(words).lower()


def has_name(names: list[str | None], wanted: set[str]) -> bool:
    for name in names:
        if name and normalize_name(name) in wanted:
            return True
    return False


def normalize_names(names: list[str]) -> set[str]:
    return {normalize_name(name) for name in names if name and name.strip()}


async def get_quotes_for_names(neo: Neo4jClient, names: list[str], limit: int) -> list[str]:
    """Tên thực thể (Việt/Anh) → node graph cùng tên/đồng nghĩa → đoạn trích trên các cạnh tri thức chạm node đó, nhiều node chung trước."""
    wanted = normalize_names(names)
    if not wanted:
        return []
    nodes = await neo.run(
        "MATCH (n) WHERE any(l IN labels(n) WHERE l STARTS WITH 'graph') "
        "RETURN n.id AS id, [n.name, n.name_en] + coalesce(n.synonyms, []) AS names"
    )
    node_ids = [node["id"] for node in nodes if has_name(node["names"], wanted)]
    if not node_ids:
        return []
    rows = await neo.run(
        """
        MATCH (n)-[r]-(m) WHERE n.id IN $ids AND r.doan_trich IS NOT NULL AND any(l IN labels(m) WHERE l STARTS WITH 'graph')
        UNWIND r.doan_trich AS quote
        RETURN quote, count(DISTINCT n) AS weight ORDER BY weight DESC, quote LIMIT $lim
        """,
        ids=node_ids, lim=limit,
    )
    return [row["quote"] for row in rows]


def find_quote_chunks(quotes: list[str], hits: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Mỗi câu trích lấy chunk đầu tiên trong kết quả tra của nó chứa nguyên văn câu đó; câu nằm vắt qua hai chunk thì bỏ."""
    chunk_by_id: dict[str, dict[str, Any]] = {}
    for quote, payloads in zip(quotes, hits, strict=True):
        squashed_quote = squash(quote)
        if not squashed_quote:
            continue
        for payload in payloads:
            if squashed_quote in squash(str(payload.get("text") or "")):
                chunk_by_id.setdefault(str(payload.get("chunk_id")), payload)
                break
    return list(chunk_by_id.values())


def get_evidence_id(item: dict[str, Any]) -> str:
    # Chứng cứ không có id riêng trong graph business: băm (sách, trang, đoạn trích) để hai cạnh cùng trích một đoạn so được với nhau
    return "ev:" + hashlib.sha1(f"{item['title']}|{item['page']}|{item['quote']}".encode()).hexdigest()[:16]


def to_book_evidence(item: dict[str, Any]) -> BookEvidence:
    return BookEvidence(id=get_evidence_id(item), document_id=item["title"], title=item["title"], original_page=item["page"], quote=item["quote"])


def is_citable_evidence(item: dict[str, Any]) -> bool:
    return bool(item.get("title")) and bool(item.get("quote")) and (item.get("page") or 0) > 0


async def match_presentations(neo: Neo4jClient, presentations: list[PatientPresentation]) -> CorePrediction:
    if not presentations:
        return CorePrediction(candidates=[])
    rows = await neo.run(
        f"""
        MATCH (d:Disease)-[h:HAS_PRESENTATION]->(p:Presentation)
        WHERE coalesce(d.disease_kind, 'disease') = 'disease' AND {_PRESENT.format(rel="h")}
        MATCH (p)-[r]->(n)
        WHERE {_ROLE_FILTER} AND {_PRESENT.format(rel="r")}
        WITH d, h, p, collect({{role: {_ROLE_OF}, id: n.id, name: n.name,
             names: [n.name, n.name_en] + coalesce(n.synonyms, []), evidence: {_EVIDENCE.format(rel="r")}}}) AS components
        RETURN d.id AS disease_id, d.name AS name, p.id AS presentation_id, p.name AS presentation_name,
               [(d)-[:IS_A*1..]->(a:Disease) | a.id] AS ancestor_ids,
               size(coalesce(h.ngu_canh, [])) > 0 AS contextual, components, {_EVIDENCE.format(rel="h")} AS evidence
        ORDER BY disease_id, presentation_id
        """,
        relations=list(_RELATIONS), aspect_roles=_ASPECT_ROLES,
    )
    all_components: list[dict[str, Any]] = []
    for row in rows:
        for component in row["components"]:
            component["evidence_ids"] = [get_evidence_id(evidence) for evidence in component["evidence"]]
            all_components.append(component)
    index = build_name_index(all_components)
    # Vị trí người bệnh cụ thể hơn sách (lòng bàn tay so với "bàn tay") vẫn khớp nhờ cây PART_OF của graph
    ancestor_rows = await neo.run(
        "MATCH (s:BodySite)-[:PART_OF*1..]->(a:BodySite) RETURN s.id AS id, collect(DISTINCT a.id) AS ancestors")
    ancestors = {row["id"]: row["ancestors"] for row in ancestor_rows}

    weights = get_specificity_weights(rows)
    best_by_disease: dict[str, DiseaseCandidate] = {}
    for presentation in presentations:
        resolved = [(component, resolve_component(component, index, ancestors)) for component in presentation.components]
        for row in rows:
            evidences = [to_book_evidence(evidence) for evidence in row["evidence"] if is_citable_evidence(evidence)]
            match = match_graph_presentation(presentation.presentation_id, resolved, row, evidences)
            if match is None:
                continue
            candidate = DiseaseCandidate(disease_id=row["disease_id"], name=row["name"], match=match, ancestor_ids=row["ancestor_ids"])
            prior = best_by_disease.get(candidate.disease_id)
            if prior is None or rank_candidate(candidate, weights) < rank_candidate(prior, weights):
                best_by_disease[candidate.disease_id] = candidate
    top_candidates = sorted(best_by_disease.values(), key=lambda candidate: rank_candidate(candidate, weights))[:3]
    return CorePrediction(candidates=top_candidates)


def build_name_index(components: list[dict[str, Any]]) -> dict[tuple[str, str], set[str]]:
    """(vai trò, tên chuẩn hoá) → id node; khoá "=" là tên giữ nguyên dấu."""
    index: dict[tuple[str, str], set[str]] = defaultdict(set)
    for component in components:
        for name in component["names"]:
            if name:
                index[component["role"], normalize_name(name)].add(component["id"])
                index[component["role"], "=" + exact_key(name)].add(component["id"])
    return index


def find_node(role: str, texts: tuple[str, ...], index: dict[tuple[str, str], set[str]]) -> str | None:
    # Khớp nguyên dấu trước: khoá bỏ dấu gộp "mông" với "móng".
    for text in texts:
        node_ids = index.get((role, "=" + exact_key(text)))
        if not node_ids:
            node_ids = index.get((role, normalize_name(text)))
        if not node_ids:
            continue
        if len(node_ids) > 1:
            return None
        return next(iter(node_ids))
    return None


async def resolve_values(neo: Neo4jClient, body: ResolveValuesInput) -> ResolvedValues:
    """Chữ người bệnh → node giá trị graph theo vai trò; tra toàn bộ node cùng nhãn, kể cả node chưa có cạnh tri thức."""
    rows = await neo.run(
        """
        UNWIND $labels AS pair
        MATCH (n) WHERE pair.label IN labels(n) AND (pair.aspect IS NULL OR n.aspect = pair.aspect)
        RETURN pair.role AS role, n.id AS id, n.name AS name, [n.name, n.name_en] + coalesce(n.synonyms, []) AS names
        """,
        labels=_VALUE_LABELS,
    )
    index = build_name_index(rows)
    name_by_id = {row["id"]: row["name"] for row in rows}
    items: list[ResolvedValue] = []
    for query in body.items:
        graph_id = find_node(query.role, (query.text, query.text_en), index)
        items.append(ResolvedValue(role=query.role, text=query.text, graph_id=graph_id, name=name_by_id.get(graph_id or "")))
    return ResolvedValues(items=items)


async def list_vocabulary(neo: Neo4jClient) -> dict[str, list[dict[str, Any]]]:
    """Giá trị graph theo vai trò (kèm vị trí cha theo PART_OF) để prompt trích dữ kiện bám đúng schema graph."""
    rows = await neo.run(
        """
        UNWIND $labels AS pair
        MATCH (n) WHERE pair.label IN labels(n) AND (pair.aspect IS NULL OR n.aspect = pair.aspect)
          AND coalesce(n.status, '') <> 'deprecated'
        OPTIONAL MATCH (n)-[:PART_OF]->(parent)
        RETURN pair.role AS role, n.id AS id, n.name AS name, coalesce(n.synonyms, []) AS synonyms, parent.name AS parent
        ORDER BY role, n.name
        """,
        labels=_VALUE_LABELS,
    )
    values_by_role: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        values_by_role[row["role"]].append({"id": row["id"], "name": row["name"], "synonyms": row["synonyms"], "parent": row["parent"]})
    return dict(values_by_role)


def resolve_component(component: PatientComponent, index: dict[tuple[str, str], set[str]],
                      ancestors: dict[str, list[str]] | None = None) -> str | None:
    # Node đã chuẩn hoá ở intake thì dùng thẳng nếu còn trong graph (vị trí: hoặc vị trí cha gần nhất có trong graph); không thì tra chữ như cũ.
    if component.graph_id:
        known_ids: set[str] = set()
        for (role, _), node_ids in index.items():
            if role == component.role:
                known_ids |= node_ids
        for graph_id in [component.graph_id, *(ancestors or {}).get(component.graph_id, [])]:
            if graph_id in known_ids:
                return graph_id
    return find_node(component.role, (component.text, component.text_en), index)


def match_graph_presentation(
    patient_presentation_id: str, resolved: list[tuple[PatientComponent, str | None]], row: dict[str, Any], evidences: list[BookEvidence],
) -> PresentationMatch | None:
    # Một mẫu là một thể / giai đoạn đã gom theo bệnh: thành phần từ nhiều câu trích của cùng mẫu được ghép, khác mẫu thì không.
    pattern_components = {(part["role"], part["id"]) for part in row["components"]}

    matched_facts: set[tuple[str, str | None]] = set()
    contradicted_facts: set[tuple[str, str | None]] = set()
    for component, node_id in resolved:
        fact = (component.role, node_id)
        if not component.present and fact in pattern_components:
            contradicted_facts.add(fact)
        if component.present and fact in pattern_components:
            matched_facts.add(fact)

    matched_facts -= contradicted_facts
    has_lesion_or_symptom = any(role in _ANCHORS for role, _ in matched_facts)
    if not has_lesion_or_symptom or not evidences:
        return None

    # Trích câu sách phủ nhiều thành phần khớp nhất để người đọc thấy ngay căn cứ
    def count_supported(evidence: BookEvidence) -> int:
        return sum(1 for part in row["components"]
                   if (part["role"], part["id"]) in matched_facts and evidence.id in part["evidence_ids"])
    evidence = max(evidences, key=count_supported)

    # Các vị trí trong cùng mẫu có thể thay thế nhau.
    has_expected_site = any(role == "SITE" for role, _ in pattern_components)
    has_matched_site = any(role == "SITE" for role, _ in matched_facts)
    if has_matched_site:
        contradicted_facts = {fact for fact in contradicted_facts if fact[0] != "SITE"}

    missing_facts = pattern_components - matched_facts - contradicted_facts
    missing_site = has_expected_site and not has_matched_site
    missing_other_facts = any(role != "SITE" for role, _ in missing_facts)
    complete = not (missing_site or missing_other_facts or contradicted_facts)

    missing_names: set[str] = set()
    contradicted_names: set[str] = set()
    for component in row["components"]:
        fact = (component["role"], component["id"])
        if fact in contradicted_facts:
            contradicted_names.add(component["name"])
        if fact in missing_facts and (component["role"] != "SITE" or missing_site):
            missing_names.add(component["name"])

    matched: list[MatchedComponent] = []
    for component, node_id in resolved:
        if node_id is not None and component.present and (component.role, node_id) in matched_facts:
            matched.append(MatchedComponent(**{**component.model_dump(), "graph_id": node_id}))

    return PresentationMatch(
        patient_presentation_id=patient_presentation_id, graph_presentation_id=row["presentation_id"],
        graph_presentation_name=row["presentation_name"], coverage="complete" if complete else "partial",
        missing=sorted(missing_names), contradicted=sorted(contradicted_names),
        contextual=row["contextual"], matched=matched, evidence=evidence,
    )


def get_specificity_weights(rows: list[dict[str, Any]]) -> dict[tuple[str, str], float]:
    """Trọng số IDF của mỗi giá trị theo số bệnh có nó: "sẩn phù" nặng hơn "đỏ", "ngứa" vốn có ở gần như mọi bệnh."""
    diseases_by_fact: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in rows:
        for component in row["components"]:
            diseases_by_fact[component["role"], component["id"]].add(row["disease_id"])
    disease_count = len({row["disease_id"] for row in rows})
    return {fact: math.log((disease_count + 1) / (len(ids) + 1)) + 1 for fact, ids in diseases_by_fact.items()}


def rank_candidate(candidate: DiseaseCandidate, weights: dict[tuple[str, str], float] | None = None) -> tuple[float, bool, int, int, str, str]:
    match = candidate.match
    unique_matches = {(component.role, component.graph_id or "") for component in match.matched}
    # tổng độ đặc hiệu của dữ kiện khớp trước: mẫu một thành phần ("ngứa") khớp trọn không được đẩy bệnh khớp nhiều dữ kiện ra khỏi top 3;
    # bằng nhau thì mẫu thiếu ít thành phần hơn (mô tả sát hơn) đứng trước
    score = sum((weights or {}).get(fact, 1.0) for fact in unique_matches)
    is_partial_match = match.coverage != "complete"
    return -round(score, 3), is_partial_match, len(match.missing), len(match.contradicted), candidate.disease_id, match.evidence.id


async def expand_diseases(neo: Neo4jClient, body: ExpandDiseasesInput) -> list[GraphDiseaseProfile]:
    # Mở 1 bước quanh bệnh: mọi mẫu biểu hiện kèm thành phần và đoạn sách, làm nền cho bước suy luận.
    # Mã nhóm (vd nhãn CNN) không có mẫu riêng: đi xuống các bệnh / thể con theo IS_A.
    rows = await neo.run(
        f"""
        MATCH (g:Disease) WHERE g.id IN $disease_ids
        MATCH (d:Disease)-[:IS_A*0..]->(g)
        WITH DISTINCT d
        MATCH (d)-[h:HAS_PRESENTATION]->(p:Presentation)
        WHERE {_PRESENT.format(rel="h")}
        OPTIONAL MATCH (p)-[r]->(n)
        WHERE {_ROLE_FILTER} AND {_PRESENT.format(rel="r")}
        WITH d, h, p, collect(DISTINCT CASE WHEN n IS NULL THEN NULL ELSE {{role: {_ROLE_OF}, graph_id: n.id, name: n.name}} END) AS components,
             size(coalesce(h.ngu_canh, [])) > 0 AS contextual
        ORDER BY d.id, p.id
        WITH d, collect({{presentation_id: p.id, name: p.name, contextual: contextual, components: components,
                         evidence: {_EVIDENCE.format(rel="h")}}}) AS presentations
        RETURN d.id AS disease_id, d.name AS name, presentations
        """,
        disease_ids=body.disease_ids, relations=list(_RELATIONS), aspect_roles=_ASPECT_ROLES,
    )
    for row in rows:
        for presentation in row["presentations"]:
            presentation["evidence"] = [to_book_evidence(e) for e in presentation["evidence"] if is_citable_evidence(e)]
    return [GraphDiseaseProfile.model_validate(row) for row in rows]


async def resolve_diseases(neo: Neo4jClient, names: list[str]) -> dict[str, str]:
    """Tên chẩn đoán bác sĩ/CNN → Disease.id; khớp nhiều bệnh thì không đoán."""
    rows = await neo.run("MATCH (d:Disease) RETURN d.id AS id, [d.name, d.name_en] + coalesce(d.synonyms, []) AS names")
    disease_ids_by_name: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        for name in row["names"]:
            if name:
                disease_ids_by_name[normalize_name(name)].add(row["id"])

    resolved: dict[str, str] = {}
    for name in names:
        if not name:
            continue
        disease_ids = disease_ids_by_name.get(normalize_name(name), set())
        if len(disease_ids) == 1:
            resolved[name] = next(iter(disease_ids))
    return resolved


async def find_diseases_by_names(neo: Neo4jClient, names: list[str], limit: int) -> list[dict[str, Any]]:
    """Tên triệu chứng/hình thái của ca → bệnh trong graph có biểu hiện hoặc dấu hiệu cùng tên, bệnh khớp nhiều tên trước."""
    wanted = normalize_names(names)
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
    matched_values: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in rows:
        if has_name(row["names"], wanted):
            matched_values[row["id"], row["disease"]].add(row["value"])

    ranked = sorted(matched_values.items(), key=lambda pair: (-len(pair[1]), pair[0][1]))
    diseases: list[dict[str, Any]] = []
    for (disease_id, name), values in ranked[:limit]:
        diseases.append({"disease_id": disease_id, "name": name, "matched": sorted(values)})
    return diseases
