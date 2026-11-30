import argparse
import asyncio
import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.config.settings import settings
from app.infra.neo4j_client import Neo4jClient
from app.scripts.build_derma_ontology import get_primekg_mondo, name_keys, parse_obo

logger = logging.getLogger("build_disease_concepts")

_ROOT = Path(__file__).resolve().parents[3]
_DATA = _ROOT / "archive" / "core" / "data_ingest"
_MONDO_OBO = _DATA / "derma_ontology" / "input" / "mondo" / "mondo.obo"
_CROSSWALK = _DATA / "derma_ontology" / "output" / "crosswalk.jsonl"
_ENTITY_MAPPING = _DATA / "primekg" / "output" / "entity_mapping.json"
_BYT = _DATA / "byt" / "output" / "pdf_guideline_2015.json"
_LABEL_MAP = _ROOT / "ai_service" / "data" / "evaluation" / "v3" / "testset" / "02_label_map.json"
_TESTSET = _ROOT / "ai_service" / "data" / "evaluation" / "v3" / "testset" / "testset.jsonl"
_OUT = _DATA / "derma_ontology" / "output" / "disease_concepts.draft.json"
_TABLE = _ROOT / "shared" / "derma_shared" / "data" / "disease_concepts.json"
_REPORT = _DATA / "derma_ontology" / "output" / "disease_concepts.report.md"
TOP_BOOK_NODES = 30
_NODES = "MATCH (d:Entity {type: 'disease'}) RETURN d.id AS id, d.name AS name, d:Derma AS derma, coalesce(d.book_mentions, 0) AS book"


def load_defs(path: Path) -> dict[str, str]:
    """Định nghĩa MONDO (parse_obo không giữ) để người kiểm đọc nghĩa thay vì đoán theo tên."""
    defs: dict[str, str] = {}
    cur = ""
    with path.open(encoding="utf-8") as source:
        for line in source:
            if line.startswith("id: "):
                cur = line[4:].strip()
            elif line.startswith("def: ") and cur.startswith("MONDO:"):
                defs[cur] = line[5:].split('" [')[0].strip('"')[:300]
    return defs


def load_icd11() -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    for line in _CROSSWALK.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["source"] == "icd11":
            for mid in row["mondo"]:
                out[mid].append(row["label"])
    return out


def get_seeds() -> list[dict[str, Any]]:
    """Nhãn cần có trong bảng: nhãn đúng / phân biệt của bộ test, lớp CNN, bệnh BYT."""
    label_map = json.loads(_LABEL_MAP.read_text(encoding="utf-8"))
    roles: dict[str, set[str]] = defaultdict(set)
    for line in _TESTSET.read_text(encoding="utf-8").splitlines():
        gold = json.loads(line).get("gold") or {}
        if gold.get("primary"):
            roles[gold["primary"]["key"]].add("primary")
        for item in gold.get("differential") or []:
            roles[item["key"]].add("differential")
    seeds = [{"source": "test", "label": key, "roles": sorted(r), "ids": label_map[key].get("ids", []),
              "status": label_map[key]["status"]} for key, r in sorted(roles.items()) if label_map[key]["status"] != "excluded"]
    # bảng map tay cnn_to_disease.json cũ đã gộp vào bảng (cnn_classes)
    concepts = json.loads(_TABLE.read_text(encoding="utf-8"))["concepts"] if _TABLE.exists() else []
    for concept in concepts:
        for cnn_class in concept.get("cnn_classes", []):
            seeds.append({"source": "cnn", "label": cnn_class, "ids": [concept["concept_id"]]})
    mapping = json.loads(_ENTITY_MAPPING.read_text(encoding="utf-8"))
    mapped = {v["byt_name_en"].lower(): v for v in mapping.values()}
    for row in json.loads(_BYT.read_text(encoding="utf-8")):
        hit = mapped.get(row["english_name"].lower())
        seeds.append({"source": "byt", "label": row["english_name"], "name_vi": row["name"], "byt_id": row["id"],
                      "ids": [hit["primekg_node_id"]] if hit else []})
    return seeds


async def load_nodes() -> list[dict[str, Any]]:
    neo4j = Neo4jClient(settings.PRIMEKG_NEO4J_URL, settings.PRIMEKG_NEO4J_USER, settings.PRIMEKG_NEO4J_PASSWORD)
    try:
        return await neo4j.run(_NODES)
    finally:
        await neo4j.close()


def build_draft(seeds: list[dict[str, Any]], nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mondo = parse_obo(_MONDO_OBO, "MONDO:")
    defs = load_defs(_MONDO_OBO)
    icd11 = load_icd11()
    by_id = {n["id"]: n for n in nodes}
    node_mondo = {n["id"]: get_primekg_mondo(n["id"], mondo) for n in nodes}
    by_mondo: dict[str, list[str]] = defaultdict(list)
    by_name: dict[str, set[str]] = defaultdict(set)
    for nid, mids in node_mondo.items():
        for mid in mids:
            by_mondo[mid].append(nid)
            for name in [mondo[mid].name, *mondo[mid].synonyms]:
                for key in name_keys(name):
                    by_name[key].add(nid)
        for key in name_keys(by_id[nid]["name"] or ""):
            by_name[key].add(nid)
    children: dict[str, list[str]] = defaultdict(list)
    for mid, term in mondo.items():
        for parent in term.parents:
            children[parent].append(mid)

    def describe(nid: str) -> dict[str, Any]:
        mids = sorted(node_mondo.get(nid, set()))
        node = by_id.get(nid, {})
        # con trực tiếp theo MONDO mà là node da liễu có trong sách: ứng viên biến thể
        kid_ids: set[str] = set()
        parent_ids: set[str] = set()
        synonyms: set[str] = set()
        icd11_codes: set[str] = set()
        for mondo_id in mids:
            for child in children[mondo_id]:
                for kid in by_mondo.get(child, []):
                    if by_id[kid]["derma"]:
                        kid_ids.add(kid)
            for parent in mondo[mondo_id].parents:
                parent_ids.update(by_mondo.get(parent, []))
            synonyms.update(mondo[mondo_id].synonyms)
            icd11_codes.update(icd11.get(mondo_id, []))
        kids = sorted(kid_ids, key=lambda kid: -by_id[kid]["book"])[:12]
        parents = sorted(parent_ids)
        return {"id": nid, "name": node.get("name"), "derma": node.get("derma"), "book": node.get("book"), "mondo": mids,
                "def": " | ".join(defs.get(m, "") for m in mids)[:300], "synonyms": sorted(synonyms)[:8],
                "icd11": sorted(icd11_codes)[:4],
                "parents": [f"{p} {by_id[p]['name']}" for p in parents],
                "children": [f"{k} {by_id[k]['name']} ({by_id[k]['book']})" for k in kids]}

    # các node da liễu được sách nhắc nhiều nhất cũng làm hạt giống
    derma_nodes = [node for node in nodes if node["derma"]]
    top_book_nodes = sorted(derma_nodes, key=lambda node: -node["book"])[:TOP_BOOK_NODES]
    seeds = seeds + [{"source": "book", "label": node["name"], "ids": [node["id"]]} for node in top_book_nodes]
    draft = []
    for seed in seeds:
        by_label: set[str] = set()
        for key in name_keys(seed["label"]):
            by_label |= by_name.get(key, set())
        candidates = sorted(set(seed["ids"]) | by_label)
        draft.append({**seed, "candidates": [describe(c) for c in candidates if c in by_id]})
    return draft


def get_mondo_name_keys(mondo_ids: set[str], mondo: dict) -> set[str]:
    keys: set[str] = set()
    for mondo_id in mondo_ids:
        if mondo_id not in mondo:
            continue
        for name in [mondo[mondo_id].name, *mondo[mondo_id].synonyms]:
            keys.update(name_keys(name))
    return keys


def get_mondo_relation(a: set[str], b: set[str], mondo: dict[str, Any]) -> str:
    """Quan hệ MONDO giữa hai tập id (member với node đại diện): bằng chứng cho quyết định gộp / biến thể."""
    def ancestors(mid: str) -> set[str]:
        seen: set[str] = set()
        stack = [mid]
        while stack:
            for p in mondo[stack.pop()].parents:
                if p in mondo and p not in seen:
                    seen.add(p)
                    stack.append(p)
        return seen

    if a & b:
        return "cùng MONDO"
    if any(mondo[m].obsolete and mondo[m].replaced_by in b for m in a if m in mondo):
        return "obsolete → replaced_by"
    def has_ancestor_in(descendants: set[str], possible_ancestors: set[str]) -> bool:
        for descendant in descendants:
            if descendant in mondo and ancestors(descendant) & possible_ancestors:
                return True
        return False

    if has_ancestor_in(a, b):
        return "is_a (con của đại diện)"
    if has_ancestor_in(b, a):
        return "is_a (cha của đại diện)"
    if get_mondo_name_keys(a, mondo) & get_mondo_name_keys(b, mondo):
        return "trùng tên / synonym"
    return "không có quan hệ MONDO"


def check_table(nodes: list[dict[str, Any]]) -> list[str]:
    """Kiểm bảng bệnh chuẩn với graph + MONDO, điền mã MONDO / ICD-11 / mã BYT, ghi báo cáo; trả về lỗi (rỗng = đạt)."""
    mondo = parse_obo(_MONDO_OBO, "MONDO:")
    icd11 = load_icd11()
    table = json.loads(_TABLE.read_text(encoding="utf-8"))
    concepts = table["concepts"]
    by_id = {n["id"]: n for n in nodes}
    byt = {row["english_name"].lower(): row["id"] for row in json.loads(_BYT.read_text(encoding="utf-8"))}
    ids = {c["concept_id"] for c in concepts}
    errors: list[str] = []
    seen: dict[str, str] = {}
    merges, parents, warnings = [], [], []
    for c in concepts:
        cid = c["concept_id"]
        rep = get_primekg_mondo(cid, mondo)
        c["mondo"] = sorted(rep)
        icd11_codes: set[str] = set()
        for mondo_id in rep:
            icd11_codes.update(icd11.get(mondo_id, []))
        c["icd11"] = sorted(icd11_codes)[:3]
        names = {c["name_en"].lower(), *(s.lower() for s in c["synonyms_en"])}
        # mã Bộ Y tế: tên tiếng Anh (hoặc đồng nghĩa) trùng tên trong hướng dẫn BYT
        c["byt"] = None
        for name in names:
            if name in byt:
                c["byt"] = byt[name]
                break
        for member in c["members"]:
            if member not in by_id:
                errors.append(f"{cid}: member {member} không có trong graph")
                continue
            if member in seen:
                errors.append(f"node {member} thuộc 2 concept: {seen[member]}, {cid}")
            seen[member] = cid
            if not by_id[member]["derma"]:
                warnings.append(f"{cid} {c['slug']}: member {member} {by_id[member]['name']} không mang :Derma")
            if member != cid:
                rel = get_mondo_relation(get_primekg_mondo(member, mondo), rep, mondo)
                merges.append((c, member, rel))
                if rel == "không có quan hệ MONDO":
                    c["confidence"] = "medium" if c["confidence"] == "high" else c["confidence"]
        if c["parent"]:
            if c["parent"] not in ids:
                errors.append(f"{cid}: parent {c['parent']} không có trong bảng")
            else:
                rel = get_mondo_relation(rep, get_primekg_mondo(c["parent"], mondo), mondo)
                parents.append((c, rel))
                # cha không có trong MONDO (nhóm theo lớp CNN / dataset, hoặc theo sách) thì không đủ 2 nguồn
                if rel == "không có quan hệ MONDO" and c["confidence"] == "high":
                    c["confidence"] = "medium"
        if c["kind"] != "group" and not c["name_vi"]:
            errors.append(f"{cid}: thiếu name_vi")
    # vòng cha
    parent_of = {c["concept_id"]: c["parent"] for c in concepts}
    for cid in parent_of:
        cur, path = cid, set()
        while cur:
            if cur in path:
                errors.append(f"vòng cha tại {cid}")
                break
            path.add(cur)
            cur = parent_of.get(cur)
    _TABLE.write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    write_report(concepts, merges, parents, warnings, errors)
    return errors


def write_report(concepts: list[dict[str, Any]], merges: list[Any], parents: list[Any], warnings: list[str], errors: list[str]) -> None:
    from collections import Counter

    lines = ["# Bảng bệnh chuẩn: báo cáo kiểm (sinh tự động bởi build_disease_concepts.py --check)", "",
             f"- {len(concepts)} concept: " + ", ".join(f"{k} {v}" for k, v in Counter(c["kind"] for c in concepts).items()),
             "- confidence: " + ", ".join(f"{k} {v}" for k, v in Counter(c["confidence"] for c in concepts).items()),
             f"- lỗi: {len(errors)}, cảnh báo: {len(warnings)}", "",
             "Bảng do AI kiểm theo MONDO, ICD-11 và sách trong graph, **chưa có bác sĩ duyệt**.", "",
             "## Gộp node (member khác node đại diện)", "", "| concept | member | quan hệ MONDO | ghi chú |", "|---|---|---|---|"]
    lines += [f"| {c['slug']} | {m} | {rel} | {c['note']} |" for c, m, rel in merges]
    lines += ["", "## Quan hệ cha / con", "", "| con | cha | quan hệ MONDO | confidence |", "|---|---|---|---|"]
    lines += [f"| {c['slug']} | {c['parent']} | {rel} | {c['confidence']} |" for c, rel in parents]
    lines += ["", "## Concept confidence medium / low", ""]
    lines += [f"- **{c['slug']}** ({c['confidence']}): {c['note']}" for c in concepts if c["confidence"] != "high"]
    lines += ["", "## Cảnh báo", "", *[f"- {w}" for w in warnings], "", "## Lỗi", "", *[f"- {e}" for e in errors]]
    _REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Bản nháp bảng bệnh chuẩn: nhãn test / CNN / BYT / bệnh nhiều trong sách + ứng viên node PrimeKG kèm MONDO, ICD-11.")
    parser.add_argument("--out", type=Path, default=_OUT)
    parser.add_argument("--check", action="store_true", help="kiểm bảng shared/derma_shared/data/disease_concepts.json, điền MONDO / ICD-11 / BYT, ghi báo cáo")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.check:
        errors = check_table(asyncio.run(load_nodes()))
        logger.info("kiểm bảng: %d lỗi → %s", len(errors), _REPORT)
        for e in errors:
            logger.error(e)
        raise SystemExit(1 if errors else 0)
    draft = build_draft(get_seeds(), asyncio.run(load_nodes()))
    args.out.write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")
    logger.info("%d nhãn nguồn → %s", len(draft), args.out)


if __name__ == "__main__":
    main()
