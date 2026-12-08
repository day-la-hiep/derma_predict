import argparse
import asyncio
import csv
import json
import logging
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config.settings import settings
from app.infra.neo4j_client import Neo4jClient

logger = logging.getLogger("build_derma_ontology")

_DATA = Path(__file__).resolve().parents[3] / "archive" / "core" / "data_ingest"
_INPUT = _DATA / "derma_ontology" / "input"
SKIN_DISEASE = "MONDO:0005093"
# Nhánh DermLex không phải bệnh (con của "DLP ENTRIES"): không dùng làm bằng chứng "là bệnh da"
_DERMLEX_NON_DISEASE = {"BODY LOCATIONS DISTRIBUTIONS", "THERAPY AND PROCEDURES", "MORPHOLOGY", "SIGNS", "Deprecated"}
_DERMLEX_ROOT = "RID13075"  # "DLP ENTRIES"
# Độ tin theo cách nối; xref "relatedTo" của MONDO không dùng vì chỉ là liên quan, không tương đương
CONFIDENCE = {"xref": 0.95, "via_dermo": 0.9, "via_icd10": 0.8, "name_exact": 0.7}
# shortcut: loại tay bệnh DermO phân loại nhầm vào nhánh da (leptospirosis nằm dưới "occupational dermatosis"); thêm khi QA thấy lọt.
MANUAL_EXCLUDE = {"MONDO:0005825"}
STRONG_SOURCES = ("icd11", "dermo", "mondo_skin")  # "dermo_systemic", "dermo_infection", "dermlex": trung bình, không đủ một mình
# Term gốc của DermO quá chung (khớp tên "disease" → MONDO:0000001); không dùng để nối
_DERMO_GENERIC = {"DERMO:0000000", "DERMO:0000001"}
# Nhánh DermO chứa bệnh toàn thân có biểu hiện da (gout, carcinoid, Sjögren…): chỉ là bằng chứng trung bình
DERMO_SYSTEMIC_BRANCH = "metabolic or systemic disease"
# Nhánh nhiễm trùng của DermO gồm cả bệnh nhiễm trùng toàn thân có phát ban (tularemia, leptospirosis, chikungunya): đo thật, chúng lọt top KG
# ca red flag dù đã lọc :Derma. Chỉ tính trung bình; nhiễm trùng da thật có ICD-11 (qua mã ICD-10 nhóm da) hoặc cây MONDO xác nhận.
DERMO_INFECTION_BRANCH = "disorder caused by infections, infestations, stings, or bites"
# ICD-11 xếp nhiễm trùng da vào chương 1 và u da vào chương 2: lấy thêm mục mà bảng ánh xạ chính thức 11→10 đưa về ICD-10 chương L
# hoặc các nhóm mã da ngoài chương L. shortcut: danh sách nhóm chọn tay; mở rộng khi QA thấy sót.
# A50–A64 (bệnh lây qua đường tình dục) và B37 (Candida): chuyên khoa ở Việt Nam là Da liễu – Hoa liễu, danh sách 65 bệnh Bộ Y tế có lậu, giang mai, herpes sinh dục…
_SKIN_ICD10_RANGES = (("L00", "L99"), ("B00", "B09"), ("B35", "B37"), ("B85", "B88"), ("C43", "C44"), ("D22", "D23"), ("A30", "A30"), ("A46", "A46"),
                      ("A50", "A64"))
_PRIMEKG_DISEASES = "MATCH (d:Entity {type: 'disease'}) RETURN d.id AS id, d.name AS name"
# Gỡ hết label cũ trước rồi gắn lại: chạy lại cho cùng kết quả, không dính bản cũ. Chỉ thêm label / thuộc tính, không đụng node hay cạnh có sẵn.
_CLEAR_DERMA = "MATCH (d:Derma) REMOVE d:Derma, d.derma_sources, d.derma_icd11, d.derma_dermo, d.derma_version"
_SET_DERMA = """
UNWIND $rows AS row
MATCH (d:Entity:Disease {id: row.id})
SET d:Derma, d.derma_sources = row.sources, d.derma_icd11 = row.icd11, d.derma_dermo = row.dermo, d.derma_version = $version
"""
_APPLY_BATCH = 500
# Bệnh dùng để kiểm (đo thật ở agent v3): nhóm đầu phải là bệnh da, nhóm sau phải bị loại
QA_KEEP = {"5083": "psoriasis", "8251": "pityriasis rubra pilaris", "8353": "PUPPP", "11292": "dermatitis, atopic", "4525": "scabies",
           "18229": "Stevens-Johnson syndrome", "15574": "chronic cutaneous lupus", "20804": "basal cell carcinoma", "5105_5012": "melanoma",
           "4592": "impetigo", "5609": "herpes zoster", "5230": "cellulitis"}
QA_DROP = {"5393": "gout", "3652": "acute urate nephropathy", "2144": "hyperuricemia", "18077": "tularemia", "5825": "leptospirosis", "17941": "chikungunya"}

_NON_WORD = re.compile(r"[^0-9a-z]+")
_SUFFIX = re.compile(r"\s*\((?:disease|disorder)\)$|\s+nos$")


def normalize_name(name: str) -> str:
    text = _SUFFIX.sub("", name.strip().lower())
    return " ".join(_NON_WORD.sub(" ", text).split())


def name_keys(name: str) -> set[str]:
    """Tên chuẩn hoá + bản đảo "x, y" → "y x" (PrimeKG / MONDO hay đảo tên)."""
    keys = {normalize_name(name)}
    parts = [p.strip() for p in name.split(",")]
    if len(parts) == 2:
        keys.add(normalize_name(f"{parts[1]} {parts[0]}"))
    return {k for k in keys if len(k) >= 3}


@dataclass
class OboTerm:
    id: str
    name: str = ""
    definition: str = ""
    synonyms: list[str] = field(default_factory=lambda: list[str]())
    # (xref, là tương đương?)
    xrefs: list[tuple[str, bool]] = field(default_factory=lambda: list[tuple[str, bool]]())
    xref_labels: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    parents: list[str] = field(default_factory=lambda: list[str]())
    subsets: list[str] = field(default_factory=lambda: list[str]())
    obsolete: bool = False
    replaced_by: str = ""


_DEFINITION = re.compile(r'^def: "((?:[^"\\]|\\.)*)"')
_SYNONYM = re.compile(r'^synonym: "(.*)" (EXACT|RELATED|BROAD|NARROW)')
_XREF = re.compile(r'^xref: (\S+)(?: "([^"]*)")?(?: \{(.*)\})?')


def parse_obo(path: Path, id_prefix: str) -> dict[str, OboTerm]:
    """Đọc file OBO (MONDO, DermO); chỉ giữ synonym EXACT."""
    terms: dict[str, OboTerm] = {}
    cur: OboTerm | None = None
    with path.open(encoding="utf-8") as source:
        for line in source:
            line = line.rstrip("\n")
            if line.startswith("["):
                cur = None
            elif line.startswith("id: ") and line[4:].startswith(id_prefix):
                cur = terms.setdefault(line[4:], OboTerm(line[4:]))
            elif cur is None:
                continue
            elif line.startswith("name: "):
                cur.name = line[6:]
            elif m := _DEFINITION.match(line):
                cur.definition = m.group(1).replace('\\"', '"')
            elif m := _SYNONYM.match(line):
                if m.group(2) == "EXACT" and "ABBREVIATION" not in line[m.end():]:
                    cur.synonyms.append(m.group(1))
            elif m := _XREF.match(line):
                ref, label, meta = m.group(1), m.group(2), m.group(3) or ""
                cur.xrefs.append((ref, "MONDO:relatedTo" not in meta))
                if label:
                    cur.xref_labels[ref] = label
            elif line.startswith("is_a: "):
                cur.parents.append(line[6:].split()[0])
            elif line.startswith("subset: "):
                cur.subsets.append(line[8:].strip())
            elif line == "is_obsolete: true":
                cur.obsolete = True
            elif line.startswith("replaced_by: "):
                cur.replaced_by = line[13:].strip()
    return terms


def parse_dermlex(path: Path) -> tuple[dict[str, str], dict[str, set[str]]]:
    """RID → tên, RID → cha (cả `Is_A` lẫn `rdfs:subClassOf`, kể cả node lồng)."""
    rdf, rdfs, ns = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}", "{http://www.w3.org/2000/01/rdf-schema#}", "{http://www.owl-ontologies.com/unnamed.owl#}"
    names: dict[str, str] = {}
    parents: dict[str, set[str]] = defaultdict(set)
    for el in ET.parse(path).getroot().iter(f"{ns}radlex_metaclass"):
        rid = el.get(f"{rdf}ID") or (el.get(f"{rdf}about") or "").lstrip("#")
        if not rid:
            continue
        name = el.find(f"{ns}Preferred_Name")
        if name is not None and name.text:
            names[rid] = name.text.strip()
        for tag in (f"{ns}Is_A", f"{rdfs}subClassOf"):
            for p in el.findall(tag):
                nested = p.find(f"{ns}radlex_metaclass")
                pid = (p.get(f"{rdf}resource") or "").lstrip("#") or (nested.get(f"{rdf}ID") if nested is not None else None)
                if pid:
                    parents[rid].add(pid)
    return names, parents


def get_descendants(root: str, parents: dict[str, Any]) -> set[str]:
    children: dict[str, list[str]] = defaultdict(list)
    for child, ps in parents.items():
        for p in ps:
            children[p].append(child)
    seen, stack = set(), [root]
    while stack:
        for c in children.get(stack.pop(), []):
            if c not in seen:
                seen.add(c)
                stack.append(c)
    return seen


def get_dermlex_disease_terms(names: dict[str, str], parents: dict[str, set[str]]) -> dict[str, str]:
    """Thuật ngữ thuộc nhánh bệnh của DermLex (bỏ vị trí, thủ thuật, hình thái, dấu hiệu)."""
    branches = [rid for rid, ps in parents.items() if _DERMLEX_ROOT in ps and names.get(rid) not in _DERMLEX_NON_DISEASE]
    keep: set[str] = set(branches)
    for b in branches:
        keep |= get_descendants(b, parents)
    return {rid: names[rid] for rid in keep if rid in names}


def is_skin_icd10(code: str) -> bool:
    head = code.split(".")[0][:3]
    return len(head) == 3 and any(lo <= head <= hi for lo, hi in _SKIN_ICD10_RANGES)


def parse_icd11_skin(path: Path, icd11_to_10: dict[str, str]) -> list[dict[str, str]]:
    """Chương 14 + mục ở chương khác mà ánh xạ 11→10 rơi vào nhóm mã da (`origin` ghi lý do)."""
    out: list[dict[str, str]] = []
    with path.open(encoding="utf-8-sig") as source:
        for r in csv.DictReader(source, delimiter="\t"):
            icd10 = icd11_to_10.get(r["Code"], "")
            origin = "ch14" if r["ChapterNo"] == "14" else f"icd10:{icd10}" if r["Code"] and is_skin_icd10(icd10) else ""
            if origin:
                out.append({"foundation": r["Foundation URI"].rsplit("/", 1)[-1], "code": r["Code"], "title": r["Title"].strip('"').lstrip("- ").strip(),
                            "kind": r["ClassKind"], "parent": (r.get("Parent") or "").rsplit("/", 1)[-1], "origin": origin})
    return out


def load_icd11_to_icd10(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8-sig") as source:
        return {r["icd11Code"]: r["icd10Code"] for r in csv.DictReader(source, delimiter="\t") if r["icd11Code"] and r["icd10Code"]}


def normalize_xref(ref: str) -> list[str]:
    """Đưa xref DermO / MONDO về cùng dạng để so: SNOMED → SCTID, ICD10 → cả ICD10CM và ICD10WHO, OMIM / OMIMPS giữ nguyên."""
    prefix, _, code = ref.partition(":")
    if prefix.startswith("SNOMEDCT"):
        return [f"SCTID:{code}"]
    if prefix in ("ICD10", "ICD10CM", "ICD10WHO"):
        return [f"ICD10:{code}"]
    return [ref]


def build_mondo_indexes(mondo: dict[str, OboTerm]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """xref (tương đương) → MONDO, tên / synonym EXACT chuẩn hoá → MONDO; bỏ term lỗi thời."""
    by_xref: dict[str, set[str]] = defaultdict(set)
    by_name: dict[str, set[str]] = defaultdict(set)
    for t in mondo.values():
        if t.obsolete:
            continue
        for ref, equivalent in t.xrefs:
            if equivalent:
                for key in normalize_xref(ref):
                    by_xref[key].add(t.id)
        for n in [t.name, *t.synonyms]:
            for key in name_keys(n):
                by_name[key].add(t.id)
    return by_xref, by_name


def link_by_name(name: str, by_name: dict[str, set[str]]) -> set[str]:
    found: set[str] = set()
    for key in name_keys(name):
        found |= by_name.get(key, set())
    return found


def get_mondo_by_xref(ref: str, by_xref: dict[str, set[str]]) -> set[str]:
    mondo_ids: set[str] = set()
    for key in normalize_xref(ref):
        mondo_ids |= by_xref.get(key, set())
    return mondo_ids


def link_dermo(dermo: dict[str, OboTerm], by_xref: dict[str, set[str]], by_name: dict[str, set[str]]) -> dict[str, tuple[set[str], str]]:
    """DermO term → (MONDO ids, cách nối) theo thứ tự ưu tiên: xref DOID / OMIM / SNOMED → xref ICD10 (thô) → tên."""
    out: dict[str, tuple[set[str], str]] = {}
    for t in dermo.values():
        if t.obsolete or t.id in _DERMO_GENERIC:
            continue
        precise: set[str] = set()
        coarse: set[str] = set()
        for ref, _ in t.xrefs:
            linked = get_mondo_by_xref(ref, by_xref)
            if ref.startswith("ICD10"):
                coarse |= linked
            elif not ref.startswith(("DERMLEX", "HP")):
                precise |= linked
        by_names: set[str] = set()
        if t.name:
            for name in [t.name, *t.synonyms]:
                by_names |= link_by_name(name, by_name)
        # gộp xref + tên: xref DermO đôi khi trỏ MONDO khác node PrimeKG cùng bệnh (vd basal cell carcinoma); ICD10 thô chỉ dùng khi không có gì khác
        found = precise | by_names
        if found:
            out[t.id] = (found, "xref" if precise else "name_exact")
        elif coarse:
            out[t.id] = (coarse, "via_icd10")
    return out


def get_dermo_branch(dermo: dict[str, OboTerm], branch_name: str) -> set[str]:
    """Term thuộc nhánh (theo mọi đường cha, không chỉ cha đầu tiên)."""
    root = next((t.id for t in dermo.values() if t.name == branch_name), None)
    return (get_descendants(root, {t.id: t.parents for t in dermo.values()}) | {root}) if root else set()


def get_dermo_systemic(dermo: dict[str, OboTerm]) -> set[str]:
    return get_dermo_branch(dermo, DERMO_SYSTEMIC_BRANCH)


def get_dermo_medium(dermo: dict[str, OboTerm]) -> tuple[set[str], set[str]]:
    """(term chỉ thuộc nhánh toàn thân, term chỉ thuộc nhánh nhiễm trùng / toàn thân). DermO cho một term nhiều cha:
    "basal cell carcinoma" vừa ở nhánh u da vừa có đường vào nhánh nhiễm trùng → còn thuộc nhánh da khác thì vẫn là bằng chứng mạnh."""
    parents = {t.id: t.parents for t in dermo.values()}
    tops = [t.id for t in dermo.values() if "DERMO:0000001" in t.parents and not t.obsolete]
    members = {top: get_descendants(top, parents) | {top} for top in tops}
    names = {t.id: t.name for t in dermo.values()}
    systemic_top = {t for t in tops if names[t] == DERMO_SYSTEMIC_BRANCH}
    infection_top = {t for t in tops if names[t] == DERMO_INFECTION_BRANCH}
    only_systemic: set[str] = set()
    only_medium: set[str] = set()
    for term in dermo:
        branches = {top for top, m in members.items() if term in m}
        if branches and branches <= systemic_top:
            only_systemic.add(term)
        elif branches and branches <= systemic_top | infection_top:
            only_medium.add(term)
    return only_systemic, only_medium


def link_dermlex(terms: dict[str, str], dermo: dict[str, OboTerm], dermo_links: dict[str, tuple[set[str], str]],
                 by_name: dict[str, set[str]]) -> dict[str, tuple[set[str], str]]:
    """DermLex không có mã chung (mã RID ≠ mã DERMLEX trong DermO): nối bằng tên — qua DermO trước, rồi thẳng MONDO."""
    dermo_by_name: dict[str, set[str]] = defaultdict(set)
    for t in dermo.values():
        if t.obsolete:
            continue
        labels = [t.name, *t.synonyms, *(lbl for ref, lbl in t.xref_labels.items() if ref.startswith("DERMLEX"))]
        for n in labels:
            for key in name_keys(n):
                dermo_by_name[key].add(t.id)
    out: dict[str, tuple[set[str], str]] = {}
    for rid, name in terms.items():
        via: set[str] = set()
        for key in name_keys(name):
            for dermo_id in dermo_by_name.get(key, set()):
                linked_mondo, _ = dermo_links.get(dermo_id, (set(), ""))
                via |= linked_mondo
        if via:
            out[rid] = (via, "via_dermo")
            continue
        direct = link_by_name(name, by_name)
        if direct:
            out[rid] = (direct, "name_exact")
    return out


def link_icd11(rows: list[dict[str, str]], icd11_to_10: dict[str, str], by_xref: dict[str, set[str]], by_name: dict[str, set[str]]) -> dict[str, tuple[set[str], str]]:
    out: dict[str, tuple[set[str], str]] = {}
    for r in rows:
        direct = by_xref.get(f"icd11.foundation:{r['foundation']}", set())
        icd10 = icd11_to_10.get(r["code"], "")
        # WHO ánh xạ về mã con (A54.9) còn MONDO hay ghi mã nhóm (A54): thử cả hai
        via10: set[str] = set()
        if icd10 and "-" not in icd10:
            for code in {icd10, icd10.split(".")[0]}:
                via10 |= by_xref.get(f"ICD10:{code}", set())
        if direct:
            out[r["foundation"]] = (direct, "xref")
        elif via10:
            out[r["foundation"]] = (via10, "via_icd10")
        elif r["title"]:
            named = link_by_name(r["title"], by_name)
            if named:
                out[r["foundation"]] = (named, "name_exact")
    return out


def get_primekg_mondo(node_id: str, mondo: dict[str, OboTerm]) -> set[str]:
    """Node PrimeKG nguồn MONDO: id là số MONDO, node gộp nối bằng `_`; id lỗi thời đổi theo `replaced_by`."""
    out: set[str] = set()
    for part in node_id.split("_"):
        if not part.isdigit():
            continue
        mid = f"MONDO:{int(part):07d}"
        term = mondo.get(mid)
        if term and term.obsolete and term.replaced_by:
            mid = term.replaced_by
        if mid in mondo:
            out.add(mid)
    return out


def classify_nodes(nodes: list[dict[str, str]], mondo: dict[str, OboTerm], evidence: dict[str, dict[str, set[str]]]) -> list[dict[str, Any]]:
    """Mỗi node bệnh PrimeKG: nguồn nào nói nó là bệnh da (qua MONDO của nó); `derma` khi có ít nhất một nguồn mạnh."""
    out: list[dict[str, Any]] = []
    for node in nodes:
        mids = get_primekg_mondo(node["id"], mondo)
        sources: dict[str, list[str]] = {}
        for source_name, by_mondo in evidence.items():
            found: set[str] = set()
            for mondo_id in mids:
                found |= by_mondo.get(mondo_id, set())
            if found:
                sources[source_name] = sorted(found)
        excluded = bool(mids) and mids <= MANUAL_EXCLUDE
        out.append({"id": node["id"], "name": node["name"], "mondo": sorted(mids), "sources": sources,
                    "derma": not excluded and any(s in sources for s in STRONG_SOURCES), **({"excluded": True} if excluded else {})})
    return out


def invert(links: dict[str, tuple[set[str], str]]) -> dict[str, set[str]]:
    by_mondo: dict[str, set[str]] = defaultdict(set)
    for code, (mids, _) in links.items():
        for m in mids:
            by_mondo[m].add(code)
    return by_mondo


async def apply_derma_labels(classified: list[dict[str, Any]], version: str) -> int:
    rows = [{"id": c["id"], "sources": sorted(c["sources"]), "icd11": c["sources"].get("icd11", []), "dermo": c["sources"].get("dermo", [])}
            for c in classified if c["derma"]]
    neo4j = Neo4jClient(settings.PRIMEKG_NEO4J_URL, settings.PRIMEKG_NEO4J_USER, settings.PRIMEKG_NEO4J_PASSWORD)
    try:
        await neo4j.run(_CLEAR_DERMA)
        for i in range(0, len(rows), _APPLY_BATCH):
            await neo4j.run(_SET_DERMA, rows=rows[i : i + _APPLY_BATCH], version=version)
        found = await neo4j.run("MATCH (d:Derma) RETURN count(d) AS c")
    finally:
        await neo4j.close()
    return int(found[0]["c"])


def get_source_version(mondo_path: Path) -> str:
    with mondo_path.open(encoding="utf-8") as f:
        mondo = next((line.split(": ", 1)[1].strip() for line in f if line.startswith("data-version:")), "?")
    return f"mondo={mondo};icd11=2026-01;dermlex=1.0"


async def load_primekg_diseases() -> list[dict[str, str]]:
    neo4j = Neo4jClient(settings.PRIMEKG_NEO4J_URL, settings.PRIMEKG_NEO4J_USER, settings.PRIMEKG_NEO4J_PASSWORD)
    try:
        return await neo4j.run(_PRIMEKG_DISEASES)
    finally:
        await neo4j.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Liên kết ICD-11 ch.14 / DermO / DermLex với PrimeKG qua MONDO; mặc định dry-run (chỉ xuất file + báo cáo), --apply để gắn :Derma vào Neo4j.")
    parser.add_argument("--out", default=str(_DATA / "derma_ontology" / "output"))
    parser.add_argument("--apply", action="store_true", help="ghi label :Derma (+ derma_sources...) vào Neo4j; mặc định chỉ dry-run")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    mondo = parse_obo(_INPUT / "mondo" / "mondo.obo", "MONDO:")
    dermo = parse_obo(_DATA / "dermo" / "input" / "dermatology.obo", "DERMO:")
    dl_names, dl_parents = parse_dermlex(_INPUT / "dermlex" / "dermlex_v1_0.owl")
    dl_disease = get_dermlex_disease_terms(dl_names, dl_parents)
    icd_to_10 = load_icd11_to_icd10(_INPUT / "icd11" / "2026-01" / "mapping" / "11To10MapToOneCategory.txt")
    icd_rows = parse_icd11_skin(_INPUT / "icd11" / "2026-01" / "simple_tabulation" / "SimpleTabulation-ICD-11-MMS-en.txt", icd_to_10)
    nodes = asyncio.run(load_primekg_diseases())

    by_xref, by_name = build_mondo_indexes(mondo)
    dermo_links = link_dermo(dermo, by_xref, by_name)
    dermlex_links = link_dermlex(dl_disease, dermo, dermo_links, by_name)
    icd_links = link_icd11(icd_rows, icd_to_10, by_xref, by_name)
    mondo_parents = {t.id: t.parents for t in mondo.values() if not t.obsolete}
    skin = get_descendants(SKIN_DISEASE, mondo_parents) | {SKIN_DISEASE}

    icd_code = {r["foundation"]: r["code"] or r["title"] for r in icd_rows}
    systemic, infection = get_dermo_medium(dermo)
    evidence = {
        "icd11": {mondo_id: {icd_code[foundation] for foundation in foundations}
                  for mondo_id, foundations in invert(icd_links).items()},
        "dermo": invert({k: v for k, v in dermo_links.items() if k not in systemic and k not in infection}),
        "dermo_systemic": invert({k: v for k, v in dermo_links.items() if k in systemic}),
        "dermo_infection": invert({k: v for k, v in dermo_links.items() if k in infection and k not in systemic}),
        "mondo_skin": {m: {SKIN_DISEASE} for m in skin},
        "dermlex": invert(dermlex_links),
    }
    classified = classify_nodes(nodes, mondo, evidence)

    with (out / "crosswalk.jsonl").open("w", encoding="utf-8") as f:
        for source, links, labels in (("icd11", icd_links, {r["foundation"]: f"{r['code']} {r['title']}".strip() for r in icd_rows}),
                                      ("dermo", dermo_links, {t.id: t.name for t in dermo.values()}),
                                      ("dermlex", dermlex_links, dl_disease)):
            for code, (mids, method) in links.items():
                f.write(json.dumps({"source": source, "code": code, "label": labels.get(code, ""), "mondo": sorted(mids),
                                    "method": method, "confidence": CONFIDENCE[method]}, ensure_ascii=False) + "\n")
    with (out / "derma_nodes.jsonl").open("w", encoding="utf-8") as f:
        for c in classified:
            if c["sources"]:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")

    write_report(out / "report.md", mondo, dermo, dl_disease, icd_rows, nodes, dermo_links, dermlex_links, icd_links, classified, skin)
    if not args.apply:
        logger.info("xong (dry-run, chưa ghi Neo4j): %s", out)
        return
    count = asyncio.run(apply_derma_labels(classified, get_source_version(_INPUT / "mondo" / "mondo.obo")))
    logger.info("đã gắn :Derma cho %d node bệnh trong Neo4j", count)


def write_report(path: Path, mondo: dict[str, OboTerm], dermo: dict[str, OboTerm], dl_disease: dict[str, str], icd_rows: list[dict[str, str]],
                 nodes: list[dict[str, str]], dermo_links: dict[str, Any], dermlex_links: dict[str, Any], icd_links: dict[str, Any],
                 classified: list[dict[str, Any]], skin: set[str]) -> None:
    derma = [c for c in classified if c["derma"]]
    by_src: Counter[str] = Counter()
    for node in classified:
        by_src.update(node["sources"])
    only_dermlex = [c for c in classified if c["sources"] and not c["derma"]]
    old_csv = _DATA / "primekg" / "output" / "derma_nodes.csv"
    old: set[str] = set()
    if old_csv.exists():
        with old_csv.open(encoding="utf-8") as source:
            old = {r["id"] for r in csv.DictReader(source) if r["type"] == "disease"}
    new_ids = {c["id"] for c in derma}
    byt = json.loads((_DATA / "byt" / "output" / "pdf_guideline_2015.json").read_text(encoding="utf-8"))
    node_by_name: dict[str, dict[str, Any]] = {}
    node_by_mondo: dict[str, dict[str, Any]] = {}
    for node in classified:
        for key in name_keys(node["name"]):
            node_by_name[key] = node
        for mondo_id in node["mondo"]:
            node_by_mondo[mondo_id] = node
    _, mondo_by_name = build_mondo_indexes(mondo)
    byt_rows = []
    for guideline in byt:
        name = guideline.get("english_name") or ""
        # khớp tên với node da liễu trước, không có thì đi qua MONDO cùng tên
        hit = None
        for key in name_keys(name):
            if key in node_by_name:
                hit = node_by_name[key]
                break
        if hit is None:
            for mondo_id in sorted(link_by_name(name, mondo_by_name)):
                if mondo_id in node_by_mondo:
                    hit = node_by_mondo[mondo_id]
                    break
        byt_rows.append((name or guideline["name"], hit))
    by_id = {c["id"]: c for c in classified}

    def method_counts(links: dict[str, Any]) -> str:
        method_counter = Counter(method for _, method in links.values())
        return ", ".join(f"{method} {count}" for method, count in method_counter.most_common())

    live_dermo = sum(1 for t in dermo.values() if not t.obsolete)
    lines = [
        "# Báo cáo liên kết ontology da liễu (dry-run, chưa ghi Neo4j)", "",
        "## Nguồn → MONDO",
        f"- ICD-11 (chương 14 {sum(1 for r in icd_rows if r['origin'] == 'ch14')} + chương khác qua ánh xạ ICD-10 da {sum(1 for r in icd_rows if r['origin'] != 'ch14')}): "
        f"{len(icd_links)}/{len(icd_rows)} mục nối được ({method_counts(icd_links)})",
        f"- DermO: {len(dermo_links)}/{live_dermo} term nối được ({method_counts(dermo_links)})",
        f"- DermLex (nhánh bệnh): {len(dermlex_links)}/{len(dl_disease)} thuật ngữ nối được ({method_counts(dermlex_links)})",
        f"- MONDO hậu duệ \"skin disease\": {len(skin)}", "",
        "## Node bệnh PrimeKG",
        f"- Tổng: {len(nodes)}; có ít nhất một nguồn: {sum(1 for c in classified if c['sources'])}; **`:Derma` (≥ 1 nguồn mạnh): {len(derma)}**",
        f"- Theo nguồn: " + ", ".join(f"{s} {by_src[s]}" for s in ("icd11", "dermo", "mondo_skin", "dermo_systemic", "dermo_infection", "dermlex")),
        f"- Chỉ có bằng chứng trung bình (DermLex / DermO nhánh toàn thân, không tính `:Derma`): {len(only_dermlex)}",
        f"- So với `derma_nodes.csv` ({len(old)}): trùng {len(old & new_ids)}, chỉ có ở bản mới {len(new_ids - old)}, bị loại so với bản cũ {len(old - new_ids)}", "",
        "## Kiểm (QA)",
    ]
    for nid, label in QA_KEEP.items():
        c = by_id.get(nid)
        lines.append(f"- phải GIỮ {label} ({nid}): {'✅' if c and c['derma'] else '❌'} {sorted(c['sources']) if c else 'không có node'}")
    for nid, label in QA_DROP.items():
        c = by_id.get(nid)
        lines.append(f"- phải LOẠI {label} ({nid}): {'✅' if c and not c['derma'] else '❌'} {sorted(c['sources']) if c else 'không có node'}")
    hit = [(n, c) for n, c in byt_rows if c]
    lines += ["", f"## 65 bệnh Bộ Y tế: tìm được node theo tên {len(hit)}/{len(byt_rows)}, trong đó `:Derma` {sum(1 for _, c in hit if c['derma'])}"]
    lines += [f"- ❌ {n} ({c['id']}) không được gắn: {sorted(c['sources'])}" for n, c in hit if not c["derma"]]
    lines += [f"- ? {n}: không tìm được node theo tên" for n, c in byt_rows if not c]
    sample_new = sorted(new_ids - old)[:15]
    lines += ["", "## Mẫu node mới được gắn (không có trong bản cũ)", *[f"- {by_id[i]['name']} ({i}): {sorted(by_id[i]['sources'])}" for i in sample_new]]
    sample_drop = sorted(old - new_ids)[:15]
    lines += ["", "## Mẫu node bản cũ bị loại", *[f"- {by_id[i]['name'] if i in by_id else '?'} ({i}): {sorted(by_id[i]['sources']) if i in by_id else '-'}" for i in sample_drop]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
