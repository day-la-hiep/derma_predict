import logging
import re
from collections.abc import Awaitable, Callable
from difflib import SequenceMatcher
from functools import cache
from typing import Any, LiteralString, cast

from app.dto.patient_fact import PatientFactInput
from app.infra.neo4j_client import Neo4jClient
from app.pipeline.document_ingest.graph_schema import ENTITY_TYPES
from app.services.knowledge_graph_service import name_variants

logger = logging.getLogger(__name__)

# Loại nút mà fact bệnh nhân có thể khớp vào; không có loại nào khác thì fact giữ dạng chữ
LINKABLE_TYPES = ("effect/phenotype", "disease", "drug", "exposure", "dermo")
_LABEL_BY_TYPE = {**{e.id: e.label for e in ENTITY_TYPES.values() if e.kg == "primekg"}, "dermo": "DermoTerm"}

# (nhãn người bệnh, loại nút) → tên tiếng Anh chuẩn; nhãn không dịch được thì vắng mặt
Translator = Callable[[list[tuple[str, str]]], Awaitable[dict[str, str]]]
# (nhãn, loại nút, tên các nút ứng viên) → {vị trí mục (từ 0): số ứng viên được chọn}; mục không có ứng viên đúng nghĩa thì vắng mặt
Chooser = Callable[[list[tuple[str, str, list[str]]]], Awaitable[dict[int, int]]]
_CANDIDATE_LIMIT = 6
# Khớp chứa chuỗi chỉ là gợi ý nên trần 0.6; độ giống tên (difflib, thư viện chuẩn thay rapidfuzz chưa cài) để xếp và so top-1/top-2.
_LOOSE_MAX_SCORE = 0.6
_HPO_XREF = re.compile(r"^HP:(\d+)")
_DERMO_XREFS: LiteralString = "MATCH (n:DermoTerm {id: $id}) RETURN n.xrefs AS xrefs"
_PHENOTYPE_BY_IDS: LiteralString = "MATCH (p:Entity {type: 'effect/phenotype'}) WHERE p.id IN $ids RETURN p.id AS id, p.name AS name ORDER BY p.id LIMIT 1"
# (câu tả, các loại node cho phép, số kết quả) → ứng viên theo nghĩa cho từng câu; xem `KgTermIndex`
TermSearch = Callable[[list[str], list[list[str]], int], Awaitable[list[list[dict[str, Any]]]]]
# Loại node được tìm theo nghĩa cho từng loại mention; thuốc / chất tiếp xúc chưa có trong collection
# DermO là ontology BỆNH: không làm ứng viên theo nghĩa cho triệu chứng / tổn thương (đo thật: "bong tróc da" → "peeling skin disorder");
# synonym DermO có xref HPO đã được gắn vào node phenotype khi dựng collection.
_SEMANTIC_TYPES = {"effect/phenotype": ["effect/phenotype"], "disease": ["disease", "dermo"], "dermo": ["dermo"]}
_MAX_CANDIDATES = 8
_HPO_ROOT = "118"  # "Phenotypic abnormality"
# Cha quá gần gốc là nhóm chung chung ("Abnormality of epidermal morphology", "Localized skin lesion") — link vào đó vô nghĩa.
# shortcut: ngưỡng chọn theo vài node da thường gặp trên Neo4j dev; đo lại khi có bộ mention gán nhãn.
MIN_PARENT_DEPTH = 5
# Cạnh PHENOTYPE_PHENOTYPE trong Neo4j có cả hai chiều nên không lấy cha theo chiều cạnh: cha = hàng xóm gần gốc HPO hơn.
_PHENOTYPE_PARENTS: LiteralString = """
UNWIND $ids AS cid
MATCH pc = shortestPath((c:Entity {type: 'effect/phenotype', id: cid})-[:PHENOTYPE_PHENOTYPE*..15]-(root:Entity {type: 'effect/phenotype', id: $root}))
WHERE c <> root
MATCH (c)-[:PHENOTYPE_PHENOTYPE]-(n:Entity {type: 'effect/phenotype'})
WHERE n <> root
MATCH pn = shortestPath((n)-[:PHENOTYPE_PHENOTYPE*..15]-(root))
WITH c, n, length(pc) AS dc, length(pn) AS dn WHERE dn < dc AND dn >= $min_depth
WITH c, n, dn ORDER BY dn DESC, n.id
RETURN c.id AS id, collect(DISTINCT {id: n.id, name: n.name})[0] AS parent
"""
_DERMO_PARENTS: LiteralString = """
UNWIND $ids AS cid
MATCH (t:DermoTerm {id: cid})-[:IS_A]->(p:DermoTerm)
WITH t, p ORDER BY p.id
RETURN t.id AS id, collect({id: p.id, name: p.name})[0] AS parent
"""


# Từ chỉ mức độ / diễn biến đứng đầu mà tên node không có ("high fever" → "Fever"): đo thật, tìm theo nghĩa cũng bỏ sót Fever cho "sốt cao".
# Cũng bỏ phủ định đứng đầu: LLM đôi khi viết nhãn "no fever" dù prompt yêu cầu nhãn không phủ định (phủ định nằm ở `assertion`).
_MODIFIERS = re.compile(r"^(?:(?:no|not|without|very|high|severe|mild|slight|persistent|chronic|acute|intense|recurrent|frequent|marked|extreme|moderate|sudden)\s+)+")


def strip_modifiers(name: str) -> str:
    return _MODIFIERS.sub("", name.strip().lower())


def get_loose_score(query: str, name: str) -> float:
    return round(_LOOSE_MAX_SCORE * SequenceMatcher(None, query.lower(), name.lower()).ratio(), 3)


@cache
def build_exact_query(object_type: str) -> LiteralString:
    # Nhãn Neo4j không tham số hoá được: chỉ nhận loại trong bảng đóng
    if object_type == "dermo":
        return (
            "MATCH (n:DermoTerm) WHERE NOT coalesce(n.is_obsolete, false) "
            "AND (toLower(n.name) IN $names OR any(s IN coalesce(n.synonyms, []) WHERE toLower(s) IN $names)) "
            "RETURN n.id AS id, n.name AS name ORDER BY n.id LIMIT 1"
        )
    label = _LABEL_BY_TYPE.get(object_type)
    if label is None:
        raise ValueError(f"không được phép: {object_type}")
    return cast(LiteralString, f"MATCH (n:Entity:{label}) WHERE toLower(n.name) IN $names RETURN n.id AS id, n.name AS name ORDER BY n.id LIMIT 1")


@cache
def build_loose_query(object_type: str) -> LiteralString:
    if object_type == "dermo":
        return (
            "MATCH (n:DermoTerm) WHERE NOT coalesce(n.is_obsolete, false) "
            "AND (toLower(n.name) CONTAINS $name OR any(s IN coalesce(n.synonyms, []) WHERE toLower(s) CONTAINS $name)) "
            "RETURN n.id AS id, n.name AS name ORDER BY size(n.name), n.id LIMIT $limit"
        )
    label = _LABEL_BY_TYPE.get(object_type)
    if label is None:
        raise ValueError(f"không được phép: {object_type}")
    return cast(
        LiteralString, f"MATCH (n:Entity:{label}) WHERE toLower(n.name) CONTAINS $name RETURN n.id AS id, n.name AS name ORDER BY size(n.name), n.id LIMIT $limit"
    )


def merge_candidates(by_string: list[dict[str, Any]], by_meaning: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gộp theo (loại, id), giữ điểm cao nhất; hai thang điểm khác nhau nên chỉ dùng để xếp và so top-1/top-2."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for c in [*by_string, *by_meaning]:
        key = (c["type"], str(c["id"]))
        if key not in merged or c["score"] > merged[key]["score"]:
            merged[key] = {"type": c["type"], "id": str(c["id"]), "name": c["name"], "score": c["score"]}
    return sorted(merged.values(), key=lambda c: c["score"], reverse=True)[:_MAX_CANDIDATES]


def _needs_link(fact: PatientFactInput) -> bool:
    return fact.kg_node_id is None and fact.object_type in LINKABLE_TYPES


class PatientFactLinker:
    def __init__(self, neo4j: Neo4jClient, translate: Translator | None = None, choose: Chooser | None = None, terms: TermSearch | None = None) -> None:
        self._neo4j = neo4j
        self._translate = translate
        self._choose = choose
        self._terms = terms

    async def _find_exact(self, object_type: str, name: str) -> str | None:
        names = sorted({v.strip().lower() for v in name_variants(name) if v.strip()})
        if not names:
            return None
        rows = await self._neo4j.run(build_exact_query(object_type), names=names)
        return rows[0]["id"] if rows else None

    async def find_link_candidates(self, text: str, text_en: str, object_type: str, limit: int = _CANDIDATE_LIMIT) -> dict[str, Any]:
        return (await self.find_link_candidates_batch([{"text": text, "text_en": text_en, "object_type": object_type}], limit))[0]

    async def find_link_candidates_batch(self, mentions: list[dict[str, str]], limit: int = _CANDIDATE_LIMIT) -> list[dict[str, Any]]:
        """Ứng viên nút cho từng mention, không ghi gì. Khớp chính xác (1.0) thì dừng; không thì gộp khớp chứa chuỗi (≤ 0.6) với tìm theo nghĩa (cosine), kèm node cha của từng ứng viên."""
        results = [await self._find_by_string(m["text"], m.get("text_en", ""), m["object_type"], limit) for m in mentions]
        need = [i for i, r in enumerate(results) if r["exact"] is None and mentions[i]["object_type"] in _SEMANTIC_TYPES]
        if need and self._terms is not None:
            queries = [" / ".join(t for t in (mentions[i]["text"], mentions[i].get("text_en", "")) if t) for i in need]
            try:
                hits = await self._terms(queries, [_SEMANTIC_TYPES[mentions[i]["object_type"]] for i in need], limit)
            except Exception as exc:  # noqa: BLE001  # chưa dựng collection / embedding lỗi: vẫn còn ứng viên khớp chuỗi
                logger.warning("link-candidates: không tìm được theo nghĩa (%s), chỉ dùng khớp chuỗi", exc)
                hits = [[] for _ in need]
            for i, found in zip(need, hits, strict=True):
                results[i]["candidates"] = merge_candidates(results[i]["candidates"], found)
        for r in results:
            if r["exact"] is None and r["candidates"]:
                try:
                    r["candidates"] = await self._attach_parents(r["candidates"])
                except Exception as exc:  # noqa: BLE001  # thiếu node cha chỉ mất phương án "lên cha", ứng viên vẫn dùng được
                    logger.warning("link-candidates: không lấy được node cha cho %s: %s", [c["id"] for c in r["candidates"]], exc)
        return results

    async def _attach_parents(self, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        parents: dict[tuple[str, str], dict[str, str]] = {}
        phenotype_ids = [c["id"] for c in candidates if c["type"] == "effect/phenotype"]
        dermo_ids = [c["id"] for c in candidates if c["type"] == "dermo"]
        if phenotype_ids:
            for r in await self._neo4j.run(_PHENOTYPE_PARENTS, ids=phenotype_ids, root=_HPO_ROOT, min_depth=MIN_PARENT_DEPTH):
                parents[("effect/phenotype", r["id"])] = {"type": "effect/phenotype", **r["parent"]}
        if dermo_ids:
            for r in await self._neo4j.run(_DERMO_PARENTS, ids=dermo_ids):
                parents[("dermo", r["id"])] = {"type": "dermo", **r["parent"]}
        return [{**c, "parent": parents.get((c["type"], c["id"]))} for c in candidates]

    async def _find_by_string(self, text: str, text_en: str, object_type: str, limit: int) -> dict[str, Any]:
        for name in (text_en, text):
            names = sorted({w for v in name_variants(name) for w in (v.strip().lower(), strip_modifiers(v)) if w}) if name else []
            if names:
                rows = await self._neo4j.run(build_exact_query(object_type), names=names)
                if rows:
                    exact = {"type": object_type, "id": rows[0]["id"], "name": rows[0]["name"], "score": 1.0}
                    xref = await self._find_hpo_xref(rows[0]["id"]) if object_type == "dermo" else None
                    return {"exact": exact, "candidates": [exact], "xref": xref}
        query = (text_en or text).strip().lower()
        rows = await self._neo4j.run(build_loose_query(object_type), name=query, limit=limit) if query else []
        candidates = [{"type": object_type, "id": r["id"], "name": r["name"], "score": get_loose_score(query, r["name"])} for r in rows]
        return {"exact": None, "candidates": sorted(candidates, key=lambda c: c["score"], reverse=True), "xref": None}

    async def _find_hpo_xref(self, dermo_id: str) -> dict[str, str] | None:
        """Term DermO có xref HPO mà PrimeKG có node phenotype tương ứng (id PrimeKG = số HPO bỏ số 0 đầu)."""
        rows = await self._neo4j.run(_DERMO_XREFS, id=dermo_id)
        hpo = [str(int(m.group(1))) for x in (rows[0]["xrefs"] if rows else None) or [] if (m := _HPO_XREF.match(str(x)))]
        if not hpo:
            return None
        found = await self._neo4j.run(_PHENOTYPE_BY_IDS, ids=hpo)
        return {"type": "effect/phenotype", "id": found[0]["id"], "name": found[0]["name"]} if found else None

    async def link_facts(self, facts: list[PatientFactInput]) -> int:
        """Điền `kg_node_id` cho fact khớp được; trả số fact vừa khớp. Chỉ khớp chính xác tên (trực tiếp, hoặc sau khi LLM dịch sang tên chuẩn): không khớp thì để trống, không đoán."""
        pending = [f for f in facts if _needs_link(f)]
        unmatched: list[PatientFactInput] = []
        linked = 0
        for fact in pending:
            node_id = await self._find_exact(fact.object_type, fact.label)
            if node_id is None:
                unmatched.append(fact)
                continue
            fact.kg_node_id, fact.link_method = node_id, "exact"
            linked += 1
        if unmatched and self._translate is not None:
            linked += await self._link_by_translation(unmatched)
        if pending:
            logger.info("patient-facts: khớp %d/%d fact vào đồ thị tri thức", linked, len(pending))
        return linked

    async def _link_by_translation(self, facts: list[PatientFactInput]) -> int:
        assert self._translate is not None
        try:
            english = await self._translate([(f.label, f.object_type) for f in facts])
        except Exception:  # noqa: BLE001  # LLM lỗi: fact giữ dạng chữ, không làm hỏng việc ghi
            logger.error("patient-facts: không dịch được %d nhãn để khớp nút", len(facts), exc_info=True)
            return 0
        linked = 0
        loose: list[tuple[PatientFactInput, list[dict[str, str]]]] = []
        for fact in facts:
            name = english.get(fact.label)
            node_id = await self._find_exact(fact.object_type, name) if name else None
            if node_id is not None:
                fact.kg_node_id, fact.link_method = node_id, "llm"
                linked += 1
                continue
            candidates = await self._find_candidates(fact.object_type, name) if name else []
            if candidates:
                loose.append((fact, candidates))
            else:
                logger.info("patient-facts: '%s' (%s) không khớp nút nào (dịch: %s)", fact.label, fact.object_type, name or "không có")
        if loose and self._choose is not None:
            linked += await self._link_by_choice(loose)
        return linked

    async def _find_candidates(self, object_type: str, name: str) -> list[dict[str, str]]:
        return await self._neo4j.run(build_loose_query(object_type), name=name.strip().lower(), limit=_CANDIDATE_LIMIT)

    async def _link_by_choice(self, loose: list[tuple[PatientFactInput, list[dict[str, str]]]]) -> int:
        assert self._choose is not None
        try:
            picked = await self._choose([(f.label, f.object_type, [c["name"] for c in cands]) for f, cands in loose])
        except Exception:  # noqa: BLE001  # LLM lỗi: fact giữ dạng chữ
            logger.error("patient-facts: không chọn được nút cho %d nhãn", len(loose), exc_info=True)
            return 0
        linked = 0
        for position, (fact, candidates) in enumerate(loose):
            index = picked.get(position)
            if index is None or not 0 <= index < len(candidates):
                logger.info("patient-facts: '%s' (%s) không có ứng viên đúng nghĩa trong %s", fact.label, fact.object_type, [c["name"] for c in candidates])
                continue
            fact.kg_node_id, fact.link_method = candidates[index]["id"], "llm"
            linked += 1
        return linked
