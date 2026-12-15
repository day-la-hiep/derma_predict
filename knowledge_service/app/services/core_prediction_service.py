import hashlib
import math
import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any, LiteralString, cast

from derma_shared.core_prediction import (
    PatientTestResult, TestScore, BookEvidence, CorePrediction, DiseaseCandidate, ExpandDiseasesInput, GraphDiseaseProfile, GraphMatch,
    MatchedComponent, PatientComponent, PatientPresentation, PresentationMatch, ResolveValuesInput, ResolvedValue, ResolvedValues,
)
from derma_shared.disease_concepts import exact_key, normalize_name

from app.infra.neo4j_client import Neo4jClient

# Thành phần của một DiseaseLesion (cặp bệnh, tổn thương): loại tổn thương và đặc điểm của nó
_RELATIONS = ("OF_TYPE", "HAS_DESCRIPTOR")
# aspect của Descriptor cho biết vai trò bên lời kể; aspect khác (bề mặt, bờ, độ sâu…) mang vai trò FEATURE.
_ASPECT_ROLES = {"màu": "COLOR", "hình dạng": "CONFIGURATION", "phân bố": "DISTRIBUTION"}
_ROLE_OF = "CASE WHEN type(r) = 'HAS_DESCRIPTOR' THEN coalesce($aspect_roles[n.aspect], 'FEATURE') ELSE 'LESION' END"
_ROLE_FILTER = "type(r) IN $relations"
# Vai trò dữ kiện → nhãn (aspect) node giá trị được tra chữ, theo thứ tự ưu tiên.
# Chỉ dùng khi tra chữ; so khớp đi theo id node nên một dữ kiện gặp được mọi đường đi chứa node đó.
_ROLE_LABELS: dict[str, list[tuple[str, str | None]]] = {
    "LESION": [("Lesion", None)],
    "COLOR": [("Descriptor", "màu")],
    "CONFIGURATION": [("Descriptor", "hình dạng")],
    "DISTRIBUTION": [("Descriptor", "phân bố")],
    "FEATURE": [("Descriptor", None)],
    "SITE": [("BodySite", None)],
    "WITH_SYMPTOM": [("Symptom", None)],
    "COURSE": [("Course", None)],
    "DRUG": [("Drug", None)],
    "EXPOSURE": [("Exposure", None)],
    "HISTORY": [("Disease", None)],
    "PATHOGEN": [("Pathogen", None)],
}
_VALUE_LABELS = sorted({label for specs in _ROLE_LABELS.values() for label, _ in specs})
_TREE_LABELS = ("BodySite", "Lesion", "Descriptor", "Symptom")

# Đường đi từ node giá trị v tới bệnh d (ngoài DiseaseLesion). Mỗi mẫu gán r = cạnh tới v (mang polarity),
# hop = cạnh tới d (cùng mang câu trích). Graph có thêm loại node hay quan hệ tới bệnh: thêm một dòng.
_PATHS: dict[str, str] = {
    "site": "MATCH (d:Disease)-[r:HAS_SITE]->(v:BodySite) WITH d, v, r, r AS hop",
    "symptom": "MATCH (d:Disease)-[r:HAS_SYMPTOM]->(v:Symptom) WITH d, v, r, r AS hop",
    # phân bố, hoặc đặc điểm sách nêu không gắn tổn thương nào
    "descriptor": "MATCH (d:Disease)-[r:HAS_DESCRIPTOR]->(v:Descriptor) WITH d, v, r, r AS hop",
    "pathogen": "MATCH (d:Disease)-[r:CAUSED_BY]->(v:Pathogen) WITH d, v, r, r AS hop",
    "trigger": "MATCH (d:Disease)-[r:TRIGGERED_BY]->(v) WITH d, v, r, r AS hop",
}
# Cổng vào danh sách: bệnh cần ít nhất một giá trị khớp đủ đặc hiệu (IDF ≥ ngưỡng, ~ có ở ≤ 4 bệnh khi graph có 36 bệnh).
# Chọn tay; IDF đổi theo số bệnh trong graph nên rà lại khi nạp thêm sách.
MIN_SPECIFICITY = 2.0
# AI gộp điểm ảnh rồi mới cắt top 3, nên trả rộng hơn để CNN xếp lại được bệnh hạng 4, 5…
TOP_K = 10

# graph business lưu chứng cứ ngay trên cạnh: ba mảng song song sach / trang_goc / doan_trich
_EVIDENCE = "[i IN range(0, size(coalesce({rel}.doan_trich, [])) - 1) | {{title: {rel}.sach[i], page: {rel}.trang_goc[i], quote: {rel}.doan_trich[i]}}]"
_PRESENT = "coalesce({rel}.polarity, 'present') = 'present'"


def get_evidence_id(item: dict[str, Any]) -> str:
    # Chứng cứ không có id riêng trong graph business: băm (sách, trang, đoạn trích) để hai cạnh cùng trích một đoạn so được với nhau
    return "ev:" + hashlib.sha1(f"{item['title']}|{item['page']}|{item['quote']}".encode()).hexdigest()[:16]


def to_book_evidence(item: dict[str, Any]) -> BookEvidence:
    return BookEvidence(id=get_evidence_id(item), document_id=item["title"], title=item["title"], original_page=item["page"], quote=item["quote"])


def is_citable_evidence(item: dict[str, Any]) -> bool:
    return bool(item.get("title")) and bool(item.get("quote")) and (item.get("page") or 0) > 0


async def rank_disease_candidates(neo: Neo4jClient, presentations: list[PatientPresentation],
                              findings: list[PatientComponent] | None = None,
                              tests: list[PatientTestResult] | None = None,
                              min_specificity: float | None = None) -> CorePrediction:
    findings = findings or []
    if not presentations and not findings:
        return CorePrediction(candidates=[])
    presentation_rows = await load_presentation_rows(neo)
    link_rows = await load_link_rows(neo)
    values: list[dict[str, Any]] = [*link_rows]
    for row in presentation_rows:
        for component in row["components"]:
            component["evidence_ids"] = [get_evidence_id(evidence) for evidence in component["evidence"]]
            values.append(component)
    index = build_name_index(values)
    # Cây PART_OF (vị trí) và IS_A (tổn thương, đặc điểm, triệu chứng): người bệnh cụ thể hơn sách ("lòng bàn tay" so với
    # "bàn tay") hay sách cụ thể hơn người bệnh ("sốt cao" so với "sốt") đều khớp; cha gần đứng trước
    ancestor_rows = await neo.run(
        "MATCH path = (s)-[:PART_OF|IS_A*1..]->(a) WHERE any(l IN labels(s) WHERE l IN $labels) "
        "WITH s, a, min(length(path)) AS depth ORDER BY depth, a.id RETURN s.id AS id, collect(a.id) AS ancestors",
        labels=list(_TREE_LABELS),
    )
    ancestors = {row["id"]: row["ancestors"] for row in ancestor_rows}
    disease_rows = await neo.run("MATCH (d:Disease)-[:IS_A*1..]->(a:Disease) RETURN d.id AS id, collect(DISTINCT a.id) AS ancestors")
    disease_ancestors = {row["id"]: row["ancestors"] for row in disease_rows}
    weights = get_specificity_weights(presentation_rows, link_rows, ancestors)

    # (dữ kiện, nhóm tổn thương hoặc None, các id node có thể là nó)
    facts: list[tuple[PatientComponent, str | None, list[str]]] = []
    grouped = [(component, presentation.presentation_id) for presentation in presentations for component in presentation.components]
    for component, group in [*grouped, *((component, None) for component in findings)]:
        # "không bị ở lòng bàn tay" không nói gì về cả bàn tay: dữ kiện phủ định không leo lên node cha
        facts.append((component, group, get_node_ids(component, index, ancestors if component.present else None)))

    names: dict[str, str] = {}
    best_patterns: dict[str, PresentationMatch] = {}
    matches: dict[str, dict[tuple[str, str, str], GraphMatch]] = defaultdict(dict)
    for row in presentation_rows:
        disease_id = row["disease_id"]
        names[disease_id] = row["name"]
        evidences = [to_book_evidence(evidence) for evidence in row["evidence"] if is_citable_evidence(evidence)]
        for presentation in presentations:
            resolved = [(component, ids) for component, group, ids in facts if group == presentation.presentation_id]
            match = match_graph_presentation(presentation.presentation_id, resolved, row, evidences, ancestors)
            prior = best_patterns.get(disease_id)
            if match and (prior is None or rank_pattern(match, weights) < rank_pattern(prior, weights)):
                best_patterns[disease_id] = match
        # mọi dữ kiện gặp thành phần của mẫu đều ghi lại, kể cả dữ kiện rời không ghép được thành mẫu
        for part in row["components"]:
            for component, group, ids in facts:
                credited_id = get_credited_id(part["id"], ids, ancestors)
                if credited_id is None:
                    continue
                add_match(matches[disease_id], component, group, "presentation", part, weights, credited_id,
                          graph_presentation_id=row["presentation_id"], agrees=component.present)

    for row in link_rows:
        names.setdefault(row["disease_id"], row["name"])
        edge_present = row["polarity"] == "present"
        for component, group, ids in facts:
            # sách "không có mặt trước cổ tay" không nói gì về cả cổ tay: cạnh phủ định không leo lên node cha
            credited_id = get_credited_id(row["id"], ids, ancestors if edge_present else {})
            # cả người bệnh lẫn sách cùng nói "không có" thì không nói lên gì về bệnh
            if credited_id is None or (not component.present and not edge_present):
                continue
            add_match(matches[row["disease_id"]], component, group, row["path"], row, weights, credited_id,
                      agrees=component.present == edge_present)

    site_chains = {component.fact_id: ids for component, _, ids in facts}
    candidates: list[DiseaseCandidate] = []
    for disease_id, matches_by_key in matches.items():
        candidate = build_candidate(disease_id, names[disease_id], keep_nearest_sites(matches_by_key.values(), site_chains),
                                    best_patterns.get(disease_id),
                                    disease_ancestors.get(disease_id, []), weights,
                                    MIN_SPECIFICITY if min_specificity is None else min_specificity)
        if candidate:
            candidates.append(candidate)
    warnings: list[str] = []
    if tests and candidates:
        test_rows = await load_test_rows(neo)
        warnings = apply_test_scores(candidates, tests, test_rows)
    return CorePrediction(candidates=sorted(candidates, key=rank_candidate)[:TOP_K], warnings=warnings)


def get_credited_id(node_id: str, fact_ids: list[str], ancestors: dict[str, list[str]]) -> str | None:
    """Node sách khớp dữ kiện thì trả id được tính điểm: node sách khi người bệnh cụ thể hơn, node người bệnh khi sách cụ thể hơn."""
    # sách "sốt cao" mà người bệnh chỉ nói "sốt": tính theo "sốt" để không cộng độ đặc hiệu của chi tiết người bệnh không nói
    for lifted_id in (node_id, *ancestors.get(node_id, [])):
        if lifted_id in fact_ids:
            return lifted_id
    return None


def keep_nearest_sites(matches: Iterable[GraphMatch], site_chains: dict[str, list[str]]) -> list[GraphMatch]:
    # một dữ kiện chỉ tính một lần cho mỗi bệnh: node sát nhất trong chuỗi cha, cha chỉ dùng khi bệnh không có con
    matches = list(matches)
    nearest: dict[str, int] = {}
    for match in matches:
        if match.fact_id in site_chains:
            depth = site_chains[match.fact_id].index(match.graph_id or "")
            nearest[match.fact_id] = min(depth, nearest.get(match.fact_id, depth))
    return [match for match in matches
            if match.fact_id not in nearest or site_chains[match.fact_id].index(match.graph_id or "") == nearest[match.fact_id]]


async def load_presentation_rows(neo: Neo4jClient) -> list[dict[str, Any]]:
    return await neo.run(
        f"""
        MATCH (d:Disease)-[h:HAS_LESION]->(p:DiseaseLesion)
        WHERE coalesce(d.disease_kind, 'disease') = 'disease' AND {_PRESENT.format(rel="h")}
        MATCH (p)-[r]->(n)
        WHERE {_ROLE_FILTER} AND {_PRESENT.format(rel="r")}
        WITH d, h, p, collect({{role: {_ROLE_OF}, relation: type(r), id: n.id, name: n.name, label: labels(n)[0], aspect: n.aspect,
             names: [n.name, n.name_en] + coalesce(n.synonyms, []), evidence: {_EVIDENCE.format(rel="r")}}}) AS components
        RETURN d.id AS disease_id, d.name AS name, p.id AS presentation_id, p.name AS presentation_name,
               size(coalesce(h.ngu_canh, [])) > 0 AS contextual, coalesce(h.incomplete, false) AS incomplete,
               coalesce(h.unmapped_terms, []) AS unmapped_terms, components, {_EVIDENCE.format(rel="h")} AS evidence
        ORDER BY disease_id, presentation_id
        """,
        relations=list(_RELATIONS), aspect_roles=_ASPECT_ROLES,
    )


async def load_link_rows(neo: Neo4jClient) -> list[dict[str, Any]]:
    existing = {row["type"] for row in await neo.run("CALL db.relationshipTypes() YIELD relationshipType AS type RETURN type")}
    rows: list[dict[str, Any]] = []
    for path, pattern in _PATHS.items():
        # graph chưa có loại quan hệ của đường đi (chưa sách nào nói tới) thì bỏ qua
        runnable = keep_existing_relations(pattern, existing)
        if runnable is None:
            continue
        query = f"""
            {runnable}
            WHERE coalesce(d.disease_kind, 'disease') = 'disease' AND coalesce(v.status, '') <> 'deprecated'
            RETURN d.id AS disease_id, d.name AS name, $path AS path, type(r) AS relation, v.id AS id, v.name AS name_value,
                   [l IN labels(v) WHERE l IN $labels][0] AS label, v.aspect AS aspect,
                   [v.name, v.name_en] + coalesce(v.synonyms, []) AS names, coalesce(r.polarity, 'present') AS polarity,
                   {_EVIDENCE.format(rel="r")} + {_EVIDENCE.format(rel="hop")} AS evidence
        """
        for row in await neo.run(cast(LiteralString, query), path=path, labels=_VALUE_LABELS):
            rows.append(row)
    return rows


_REL_TYPES = re.compile(r"\[(\w*):([A-Z_|]+)\]")


def keep_existing_relations(pattern: str, existing: set[str]) -> str | None:
    """Bỏ loại quan hệ graph chưa có khỏi mẫu (Neo4j cảnh báo mỗi loại không tồn tại); cả một vị trí không còn loại nào thì bỏ đường đi."""
    missing_slot = False

    def keep(found: re.Match[str]) -> str:
        nonlocal missing_slot
        kept = [name for name in found.group(2).split("|") if name in existing]
        if not kept:
            missing_slot = True
            return found.group(0)
        return f"[{found.group(1)}:{'|'.join(kept)}]"

    rewritten = _REL_TYPES.sub(keep, pattern)
    return None if missing_slot else rewritten


def add_match(matches: dict[tuple[str, str, str], GraphMatch], component: PatientComponent, group: str | None, path: str,
              node: dict[str, Any], weights: dict[str, float], credited_id: str, *, graph_presentation_id: str | None = None,
              agrees: bool) -> None:
    key = (component.fact_id, path, node["id"])
    if key in matches:
        return
    evidence = None
    for item in node["evidence"]:
        if is_citable_evidence(item):
            evidence = to_book_evidence(item)
            break
    matches[key] = GraphMatch(
        **{**component.model_dump(), "graph_id": credited_id}, path=path, relation=node["relation"],  # type: ignore[arg-type]
        graph_name=get_value_name(node), graph_presentation_id=graph_presentation_id,
        patient_presentation_id=group, agrees=agrees, specificity=round(weights.get(credited_id, 1.0), 3), evidence=evidence,
    )


def get_value_name(node: dict[str, Any]) -> str:
    # dòng đường đi có cả tên bệnh (`name`) lẫn tên node giá trị (`name_value`); thành phần mẫu chỉ có `name`
    name = node["name_value"] if "name_value" in node else node["name"]
    return name or node["id"]


# chấm điểm một bệnh từ các dữ kiện khớp, trả None nếu bệnh không đủ điều kiện gợi ý
def build_candidate(disease_id: str, name: str, matches: list[GraphMatch], pattern: PresentationMatch | None,
                    ancestor_ids: list[str], weights: dict[str, float], min_specificity: float) -> DiseaseCandidate | None:
    # phải có ít nhất một dữ kiện người bệnh có và sách cũng ghi có
    supporting = [match for match in matches if match.agrees and match.present]
    if not supporting:
        return None
    # chỉ khớp các dữ kiện phổ biến thì chưa đủ để gợi ý bệnh
    most_specific = max(supporting, key=lambda match: match.specificity)
    if most_specific.specificity < min_specificity:
        return None

    evidence = pattern.evidence if pattern else None
    if evidence is None:
        for match in sorted(supporting, key=lambda match: -match.specificity):
            if match.evidence:
                evidence = match.evidence
                break
    # không có câu sách để dẫn thì không gợi ý bệnh
    if evidence is None:
        return None

    supported_ids = {match.graph_id or "" for match in supporting}
    # dữ kiện trái sách bị trừ đúng bằng trọng số của node
    contradicted_ids = {match.graph_id or "" for match in matches if not match.agrees} - supported_ids
    score = sum(weights.get(node_id, 1.0) for node_id in supported_ids) - sum(weights.get(node_id, 1.0) for node_id in contradicted_ids)
    return DiseaseCandidate(disease_id=disease_id, name=name, score=round(score, 3), matches=matches, evidence=evidence,
                            match=pattern, ancestor_ids=ancestor_ids)


def get_value_roles(label: str | None, aspect: str | None) -> list[tuple[str, int]]:
    roles: list[tuple[str, int]] = []
    for role, specs in _ROLE_LABELS.items():
        for priority, (spec_label, spec_aspect) in enumerate(specs):
            if label == spec_label and (spec_aspect is None or aspect == spec_aspect):
                roles.append((role, priority))
    return roles


def build_name_index(values: list[dict[str, Any]]) -> dict[tuple[str, int, str], set[str]]:
    """(vai trò, thứ tự nhãn, tên chuẩn hoá) → id node; khoá "=" là tên giữ nguyên dấu."""
    index: dict[tuple[str, int, str], set[str]] = defaultdict(set)
    for value in values:
        for role, priority in get_value_roles(value.get("label"), value.get("aspect")):
            for name in value["names"]:
                if name:
                    index[role, priority, normalize_name(name)].add(value["id"])
                    index[role, priority, "=" + exact_key(name)].add(value["id"])
    return index


def find_node(role: str, texts: tuple[str, ...], index: dict[tuple[str, int, str], set[str]]) -> str | None:
    for priority in range(len(_ROLE_LABELS.get(role, []))):
        for text in texts:
            if not text:
                continue
            # Khớp nguyên dấu trước: khoá bỏ dấu gộp "mông" với "móng".
            node_ids = index.get((role, priority, "=" + exact_key(text)))
            if not node_ids:
                node_ids = index.get((role, priority, normalize_name(text)))
            if not node_ids:
                continue
            # khớp nhiều node thì không đoán
            if len(node_ids) > 1:
                return None
            return next(iter(node_ids))
    return None


async def load_value_nodes(neo: Neo4jClient) -> list[dict[str, Any]]:
    return await neo.run(
        """
        MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) AND coalesce(n.status, '') <> 'deprecated'
        OPTIONAL MATCH (n)-[:PART_OF]->(parent)
        RETURN n.id AS id, n.name AS name, [l IN labels(n) WHERE l IN $labels][0] AS label, n.aspect AS aspect,
               [n.name, n.name_en] + coalesce(n.synonyms, []) AS names, coalesce(n.synonyms, []) AS synonyms, parent.name AS parent
        ORDER BY n.name
        """,
        labels=_VALUE_LABELS,
    )


async def resolve_values(neo: Neo4jClient, body: ResolveValuesInput) -> ResolvedValues:
    """Chữ người bệnh → node giá trị graph theo vai trò; tra toàn bộ node cùng nhãn, kể cả node chưa có cạnh tri thức."""
    rows = await load_value_nodes(neo)
    index = build_name_index(rows)
    name_by_id = {row["id"]: row["name"] for row in rows}
    items: list[ResolvedValue] = []
    for query in body.items:
        graph_id = find_node(query.role, (query.text,), index)
        items.append(ResolvedValue(role=query.role, text=query.text, graph_id=graph_id, name=name_by_id.get(graph_id or "")))
    return ResolvedValues(items=items)


def get_node_ids(component: PatientComponent, index: dict[tuple[str, int, str], set[str]],
                 ancestors: dict[str, list[str]] | None = None) -> list[str]:
    """Các id node có thể là dữ kiện: id đã chuẩn hoá ở intake, id tra theo chữ, kèm node cha theo PART_OF / IS_A."""
    found = find_node(component.role, (component.text,), index)
    node_ids: list[str] = []
    for node_id in (component.graph_id, found):
        if not node_id:
            continue
        for candidate in (node_id, *(ancestors or {}).get(node_id, [])):
            if candidate not in node_ids:
                node_ids.append(candidate)
    return node_ids


def match_graph_presentation(
    patient_presentation_id: str, resolved: list[tuple[PatientComponent, list[str]]], row: dict[str, Any], evidences: list[BookEvidence],
    ancestors: dict[str, list[str]] | None = None,
) -> PresentationMatch | None:
    # Một mẫu là một thể / giai đoạn đã gom theo bệnh: thành phần từ nhiều câu trích của cùng mẫu được ghép, khác mẫu thì không.
    role_by_id = {part["id"]: part["role"] for part in row["components"]}
    # thành phần sách cụ thể hơn người bệnh ("sốt cao" so với "sốt") vẫn khớp qua node cha; khớp đúng node được ưu tiên
    part_by_lifted_id = {part_id: part_id for part_id in role_by_id}
    for part_id in role_by_id:
        for ancestor_id in (ancestors or {}).get(part_id, []):
            part_by_lifted_id.setdefault(ancestor_id, part_id)

    matched_ids: set[str] = set()
    contradicted_ids: set[str] = set()
    matched_pairs: list[tuple[PatientComponent, str]] = []
    for component, node_ids in resolved:
        node_id = None
        for candidate in node_ids:
            if candidate in part_by_lifted_id:
                node_id = part_by_lifted_id[candidate]
                break
        if node_id is None:
            continue
        if component.present:
            matched_ids.add(node_id)
            matched_pairs.append((component, node_id))
        else:
            contradicted_ids.add(node_id)

    matched_ids -= contradicted_ids
    if not matched_ids or not evidences:
        return None

    # Trích câu sách phủ nhiều thành phần khớp nhất để người đọc thấy ngay căn cứ
    def count_supported(evidence: BookEvidence) -> int:
        return sum(1 for part in row["components"] if part["id"] in matched_ids and evidence.id in part["evidence_ids"])
    evidence = max(evidences, key=count_supported)

    # Các vị trí trong cùng mẫu có thể thay thế nhau.
    has_expected_site = "SITE" in role_by_id.values()
    has_matched_site = any(role_by_id[node_id] == "SITE" for node_id in matched_ids)
    if has_matched_site:
        contradicted_ids = {node_id for node_id in contradicted_ids if role_by_id[node_id] != "SITE"}

    missing_ids = set(role_by_id) - matched_ids - contradicted_ids
    missing_site = has_expected_site and not has_matched_site
    missing_other_facts = any(role_by_id[node_id] != "SITE" for node_id in missing_ids)
    complete = not (missing_site or missing_other_facts or contradicted_ids or row.get("incomplete", False))

    missing_names: set[str] = {f"Chưa ánh xạ: {text}" for text in row.get("unmapped_terms", [])}
    contradicted_names: set[str] = set()
    for part in row["components"]:
        if part["id"] in contradicted_ids:
            contradicted_names.add(part["name"])
        if part["id"] in missing_ids and (part["role"] != "SITE" or missing_site):
            missing_names.add(part["name"])

    matched: list[MatchedComponent] = []
    for component, node_id in matched_pairs:
        if node_id in matched_ids:
            matched.append(MatchedComponent(**{**component.model_dump(), "graph_id": node_id}))

    return PresentationMatch(
        patient_presentation_id=patient_presentation_id, graph_presentation_id=row["presentation_id"],
        graph_presentation_name=row["presentation_name"], coverage="complete" if complete else "partial",
        missing=sorted(missing_names), contradicted=sorted(contradicted_names),
        contextual=row["contextual"], matched=matched, evidence=evidence,
    )


# tính trọng số IDF cho từng node: càng ít bệnh có thì trọng số càng cao
def get_specificity_weights(presentation_rows: list[dict[str, Any]], link_rows: list[dict[str, Any]],
                            ancestors: dict[str, list[str]]) -> dict[str, float]:
    # gom các bệnh nối tới từng node, qua biểu hiện tổn thương hoặc nối thẳng
    diseases_by_feature: dict[str, set[str]] = defaultdict(set)
    for row in presentation_rows:
        for component in row["components"]:
            diseases_by_feature[component["id"]].add(row["disease_id"])
    for row in link_rows:
        diseases_by_feature[row["id"]].add(row["disease_id"])
    # node cha tính cả bệnh của node con
    for node_id, ids in list(diseases_by_feature.items()):
        for ancestor_id in ancestors.get(node_id, []):
            diseases_by_feature[ancestor_id] = diseases_by_feature.get(ancestor_id, set()) | ids
    disease_count = len({row["disease_id"] for row in [*presentation_rows, *link_rows]})
    return {node_id: math.log((disease_count + 1) / (len(ids) + 1)) for node_id, ids in diseases_by_feature.items()}


def rank_pattern(match: PresentationMatch, weights: dict[str, float]) -> tuple[float, bool, int]:
    score = sum(weights.get(component.graph_id or "", 1.0) for component in match.matched)
    return -round(score, 3), match.coverage != "complete", len(match.missing)


def rank_candidate(candidate: DiseaseCandidate) -> tuple[float, bool, bool, int, int, str]:
    # tổng độ đặc hiệu trước: mẫu một thành phần ("ngứa") khớp trọn không đẩy bệnh khớp nhiều dữ kiện ra khỏi top;
    # bằng nhau thì bệnh có mẫu khớp, mẫu khớp trọn, thiếu ít thành phần, ít mâu thuẫn đứng trước
    match = candidate.match
    has_complete_pattern = match is not None and match.coverage == "complete"
    missing = len(match.missing) if match else 0
    contradictions = sum(1 for item in candidate.matches if not item.agrees)
    return -candidate.score, match is None, not has_complete_pattern, missing, contradictions, candidate.disease_id


async def expand_diseases(neo: Neo4jClient, body: ExpandDiseasesInput) -> list[GraphDiseaseProfile]:
    # Mở 1 bước quanh bệnh: mọi mẫu biểu hiện kèm thành phần và đoạn sách, làm nền cho bước suy luận.
    # Mã nhóm (vd nhãn CNN) không có mẫu riêng: đi xuống các bệnh / thể con theo IS_A.
    rows = await neo.run(
        f"""
        MATCH (g:Disease) WHERE g.id IN $disease_ids
        MATCH (d:Disease)-[:IS_A*0..]->(g)
        WITH DISTINCT d
        MATCH (d)-[h:HAS_LESION]->(p:DiseaseLesion)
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


async def get_test_results(neo: Neo4jClient, test_id: str) -> list[dict[str, Any]]:
    return await neo.run(
        """MATCH (ti:TestInterpretation)-[:OF_TEST]->(t:Test {id: $test_id})
        WHERE trim(coalesce(ti.result, '')) <> ''
        RETURN DISTINCT ti.result AS result, coalesce(ti.when, '') AS when
        ORDER BY result, when""",
        test_id=test_id,
    )


async def load_test_rows(neo: Neo4jClient) -> list[dict[str, Any]]:
    return await neo.run(
        f"""MATCH (ti:TestInterpretation)-[:OF_TEST]->(t:Test)
        MATCH (ti)-[r:INDICATES]->(d:Disease)
        WHERE coalesce(d.disease_kind, 'disease') = 'disease'
        RETURN t.id AS test_id, t.name AS test_name, ti.result AS result,
               coalesce(ti.when, '') AS when, r.polarity AS polarity,
               d.id AS disease_id, {_EVIDENCE.format(rel="r")} AS evidence"""
    )


# cộng hoặc trừ điểm cho từng bệnh theo kết quả xét nghiệm, trả về danh sách cảnh báo
def apply_test_scores(candidates: list[DiseaseCandidate], tests: list[PatientTestResult],
                      rows: list[dict[str, Any]]) -> list[str]:
    # IDF theo cặp xét nghiệm/kết quả, không theo số bản trích hay ID diễn giải của từng sách.
    diseases = {row["disease_id"] for row in rows}
    linked: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in rows:
        linked[row["test_id"], exact_key(str(row["result"] or ""))].add(row["disease_id"])
    warnings: list[str] = []
    for test in tests:
        if not any(row["test_id"] == test.test_id and exact_key(str(row["result"] or "")) == exact_key(test.result) for row in rows):
            warnings.append(f"{test.test_id}: kết quả chưa khớp diễn giải trong graph; chưa tính điểm.")
    for candidate in candidates:
        for test_id in dict.fromkeys(test.test_id for test in tests):
            observations = [test for test in tests if test.test_id == test_id]
            # Các mẫu cùng xét nghiệm cho kết quả khác nhau cần bác sĩ phân xử trước.
            if len({exact_key(test.result) for test in observations}) != 1:
                warnings.append(f"Xét nghiệm {test_id} có kết quả khác nhau; chưa tính điểm.")
                continue
            observation = observations[0]
            matched = [row for row in rows if row["test_id"] == test_id
                       and row["disease_id"] == candidate.disease_id
                       and exact_key(str(row["result"] or "")) == exact_key(observation.result)]
            if not matched:
                continue
            eligible = [row for row in matched if not str(row["when"]).strip() and "%" not in str(row["result"])
                        and row["polarity"] in ("supports", "rules_out")
                        and any(is_citable_evidence(item) for item in row["evidence"])]
            if not eligible or len({row["polarity"] for row in eligible}) != 1:
                warnings.append(f"{matched[0]['test_name']}: kết quả có điều kiện, dạng thống kê hoặc chứng cứ chưa rõ; chưa tính điểm.")
                continue
            row = eligible[0]
            weight = math.log((len(diseases) + 1) / (len(linked[test_id, exact_key(observation.result)]) + 1))
            signed_weight = round(weight if row["polarity"] == "supports" else -weight, 3)
            evidence = next(item for item in row["evidence"] if is_citable_evidence(item))
            candidate.test_scores.append(TestScore(
                test_id=test_id, source_ref=observation.source_ref, name=row["test_name"], result=observation.result,
                polarity=row["polarity"], weight=signed_weight, evidence=to_book_evidence(evidence),
            ))
            candidate.score = round(candidate.score + signed_weight, 3)
    return list(dict.fromkeys(warnings))
