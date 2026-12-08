import argparse
import csv
import hashlib
import html
import json
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

from derma_shared.disease_concepts import normalize_name

from app.pipeline.standard_graph.reference import REFERENCE_DIR, REFERENCE_FILE, build_reference_index, search_reference
from app.scripts.build_derma_ontology import OboTerm, parse_obo

SEED = Path(__file__).resolve().parents[2] / "graph_seed"
SOURCES = SEED / "sources"
SNOMED_VN = SOURCES / "snomed_vn"
ILDS_TERMS = SOURCES / "ilds-2016-terms.json"
MANIFEST = REFERENCE_DIR / "manifest.json"

# Phụ lục QĐ của Bộ Y tế: nhánh SNOMED → (file bảng, file PDF ký, tiền tố mã dùng chung, loại graph được tra)
SNOMED_LISTS = {
    "morphologic abnormality": {"decision": "QĐ 2493/QĐ-BYT ngày 04/8/2025", "pdf": "qd_2493_morphologic_abnormality.pdf",
                                "local_prefix": "62", "kinds": ["Lesion", "Descriptor"]},
    "body structure": {"decision": "QĐ 2427/QĐ-BYT năm 2025", "pdf": "qd_2427_body_structure.pdf",
                       "local_prefix": "61", "kinds": ["BodySite"]},
    "finding": {"decision": "QĐ 2805/QĐ-BYT năm 2025, Phụ lục 02", "pdf": "qd_2805_finding.pdf", "xlsx": "qd_2805_finding.xlsx",
                "local_prefix": "20", "kinds": ["Symptom", "ClinicalSign", "SystemicFinding", "Descriptor"]},
    "allergy": {"decision": "QĐ 2805/QĐ-BYT năm 2025, Phụ lục 01", "pdf": "qd_2805_allergy.pdf", "xlsx": "qd_2805_allergy.xlsx",
                "local_prefix": "20", "kinds": ["Allergen"]},
}
# HPO: nhánh gốc → loại graph; mức độ / bên không phải node graph nhưng là giá trị của ô nhập
HPO_BRANCHES = {
    "HP:0000118": ["Symptom", "ClinicalSign", "SystemicFinding", "Lesion", "Descriptor"],
    "HP:0031797": ["Course"],
    "HP:0012824": ["Qualifier"],
    "HP:0012831": ["Qualifier"],
}
UBERON_ROOT = "UBERON:0000475"
# chỉ bỏ tag nhánh; ngoặc khác ở cuối là tên phụ ("Mụn cóc nhỏ (papule)") nên giữ
_TAG = re.compile(r"\s*\((bất thường hình thái|cấu trúc cơ thể|phát hiện|dị ứng|morphologic abnormality|body structure|finding)\)\s*$")
_WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>')
_TAG_WORDS = {"morphologic", "abnormality", "body", "structure"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def strip_tag(label: str) -> str:
    # "Sẩn (bất thường hình thái)" → "Sẩn": nhánh đã lưu riêng, giữ tag làm nhiễu khi so tên
    return _TAG.sub("", " ".join(label.split())).strip()


def read_xlsx_rows(path: Path) -> list[list[str]]:
    namespace = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            for item in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall("a:si", namespace):
                shared.append("".join(text.text or "" for text in item.iter(f"{{{namespace['a']}}}t")))
        rows = []
        for row in ET.fromstring(archive.read("xl/worksheets/sheet1.xml")).iter(f"{{{namespace['a']}}}row"):
            cells = []
            for cell in row.findall("a:c", namespace):
                value = cell.find("a:v", namespace)
                if value is None or value.text is None:
                    cells.append("")
                else:
                    cells.append(shared[int(value.text)] if cell.get("t") == "s" else value.text)
            rows.append(cells)
    return rows


def find_pdf_pages(pdf: Path, local_prefix: str) -> dict[str, int]:
    """Mã dùng chung → trang trong PDF ký, để locator trỏ được về văn bản chính thức."""
    text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True, text=True).stdout
    pages: dict[str, int] = {}
    pattern = re.compile(rf"^\s*({local_prefix}\d{{5}})\s", re.MULTILINE)
    for number, page in enumerate(text.split("\f"), start=1):
        for match in pattern.finditer(page):
            pages.setdefault(match.group(1), number)
    return pages


def parse_snomed_pdf(pdf: Path, local_prefix: str) -> list[dict]:
    """Đọc bảng 5 cột của phụ lục theo toạ độ chữ: mã dùng chung | tên Việt | SCTID | tên Anh | nhánh."""
    output = subprocess.run(["pdftotext", "-bbox", str(pdf), "-"], check=True, capture_output=True, text=True).stdout
    code_pattern = re.compile(rf"^{local_prefix}\d{{5}}$")
    rows: list[dict] = []
    tag_left = None
    for number, page in enumerate(output.split("<page ")[1:], start=1):
        size = re.match(r'width="[\d.]+" height="([\d.]+)"', page)
        height = float(size.group(1)) if size else 792.0
        # bỏ số trang ở chân trang, nếu không nó dính vào dòng cuối của trang
        words = [(float(x0), float(y0), float(x1), html.unescape(text)) for x0, y0, x1, _, text in _WORD.findall(page)
                 if float(y0) < height - 40]
        codes = sorted((w for w in words if code_pattern.match(w[3]) and w[0] < 120), key=lambda w: w[1])
        if not codes:
            continue
        code_right = max(w[2] for w in codes)
        sctids = [w for w in words if re.fullmatch(r"\d{6,18}", w[3]) and w[0] > code_right + 40]
        if not sctids:
            continue
        sct_left, sct_right = min(w[0] for w in sctids), max(w[2] for w in sctids)
        # cột nhánh ("body structure"…) là cột phải cùng; tên Anh cũng có chữ "body"/"structure" nên chỉ lấy cụm sát lề phải
        tag_words = [w[0] for w in words if w[3] in _TAG_WORDS and w[0] > sct_right]
        if tag_words:
            tag_left = min(x for x in tag_words if x > max(tag_words) - 40)
        if tag_left is None:
            raise ValueError(f"{pdf.name} trang {number}: không xác định được cột nhánh")
        for position, code in enumerate(codes):
            top = code[1] - 2
            bottom = codes[position + 1][1] - 2 if position + 1 < len(codes) else float("inf")
            cell = sorted((w for w in words if top <= w[1] < bottom), key=lambda w: (round(w[1]), w[0]))
            sctid = next((w[3] for w in cell if w in sctids), "")
            vi = [w[3] for w in cell if code_right < w[0] < sct_left - 1]
            en = [w[3] for w in cell if sct_right < w[0] < tag_left - 1]
            rows.append({"local_code": code[3], "sctid": sctid, "label_vi": join_words(vi), "label_en": join_words(en), "page": number})
    return rows


def join_words(words: list[str]) -> str:
    # chữ bị ngắt dòng sau dấu gạch ("B-" + "cell") thì nối liền
    text = ""
    for word in words:
        text += word if text.endswith("-") and not text.endswith(" -") else (" " + word if text else word)
    return text


def build_snomed_vn() -> tuple[list[dict], dict]:
    rows: list[dict] = []
    files: dict[str, str] = {}
    for hierarchy, spec in SNOMED_LISTS.items():
        pdf = SNOMED_VN / spec["pdf"]
        files[spec["pdf"]] = sha256(pdf)
        if "xlsx" in spec:
            # bảng tính cùng nội dung phụ lục, đọc chắc hơn PDF; trang lấy từ PDF ký
            files[spec["xlsx"]] = sha256(SNOMED_VN / spec["xlsx"])
            pages = find_pdf_pages(pdf, spec["local_prefix"])
            entries = []
            for cells in read_xlsx_rows(SNOMED_VN / spec["xlsx"]):
                if len(cells) >= 4 and re.fullmatch(r"\d{7}", cells[0].strip()) and cells[2].strip():
                    entries.append({"local_code": cells[0].strip(), "sctid": cells[2].strip(), "label_vi": cells[1],
                                    "label_en": cells[3], "page": pages.get(cells[0].strip())})
        else:
            entries = parse_snomed_pdf(pdf, spec["local_prefix"])
        for entry in entries:
            if not entry["sctid"]:
                continue
            rows.append({
                "id": f"SNOMEDCT:{entry['sctid']}", "source": "SNOMED_VN", "source_version": spec["decision"],
                "kinds": spec["kinds"], "hierarchy": hierarchy,
                "label_en": strip_tag(entry["label_en"]) or None, "label_vi": strip_tag(entry["label_vi"]) or None,
                "synonyms_en": [], "synonyms_vi": [], "definition_en": None, "parents": [],
                "locator": {"decision": spec["decision"], "file": spec["pdf"], "page": entry["page"], "local_code": entry["local_code"]},
                "supports": ["label_en", "label_vi", "alignment"],
            })
    return rows, files


def get_descendants(terms: dict[str, OboTerm], root: str) -> set[str]:
    children: dict[str, list[str]] = defaultdict(list)
    for term in terms.values():
        for parent in term.parents:
            children[parent].append(term.id)
    seen, stack = set(), [root]
    while stack:
        node = stack.pop()
        if node not in seen:
            seen.add(node)
            stack.extend(children[node])
    return seen


def obo_version(path: Path) -> str:
    with path.open(encoding="utf-8") as source:
        for line in source:
            if line.startswith("data-version:"):
                return line.partition(":")[2].strip()
    return ""


def build_obo_rows(source: str, path: Path, prefix: str, kinds_by_id: dict[str, list[str]]) -> list[dict]:
    terms = {term_id: term for term_id, term in parse_obo(path, prefix).items() if not term.obsolete}
    version = obo_version(path)
    rows = []
    for term_id in sorted(kinds_by_id):
        term = terms[term_id]
        supports = ["label_en", "definition_en"] if term.definition else ["label_en"]
        rows.append({
            "id": term_id, "source": source, "source_version": version, "kinds": kinds_by_id[term_id],
            "label_en": term.name, "label_vi": None,
            "synonyms_en": [s for s in dict.fromkeys(term.synonyms) if s != term.name], "synonyms_vi": [],
            "definition_en": term.definition or None, "parents": term.parents,
            "locator": {"file": path.name, "id": term_id}, "supports": supports,
        })
    return rows


def build_hpo() -> list[dict]:
    path = SOURCES / "hp.obo"
    terms = {term_id: term for term_id, term in parse_obo(path, "HP:").items() if not term.obsolete}
    kinds_by_id: dict[str, list[str]] = {}
    for root, kinds in HPO_BRANCHES.items():
        for term_id in get_descendants(terms, root) - {root}:
            kinds_by_id[term_id] = sorted(set(kinds_by_id.get(term_id, [])) | set(kinds))
    return build_obo_rows("HPO", path, "HP:", kinds_by_id)


def build_uberon() -> list[dict]:
    path = SOURCES / "uberon-basic.obo"
    terms = {term_id: term for term_id, term in parse_obo(path, "UBERON:").items() if not term.obsolete}
    # vùng cơ thể + các cấu trúc HPO hay dùng (pheno_slim), bỏ phần giải phẫu phôi / mô học không dùng cho vị trí tổn thương
    site_ids = get_descendants(terms, UBERON_ROOT) | {term_id for term_id, term in terms.items() if "pheno_slim" in term.subsets}
    return build_obo_rows("UBERON", path, "UBERON:", {term_id: ["BodySite"] for term_id in site_ids if term_id in terms})


def build_drugbank() -> list[dict]:
    rows = []
    with (SOURCES / "drugbank-drugs.csv").open(encoding="utf-8", newline="") as source:
        for drug in csv.DictReader(source):
            rows.append({
                "id": f"DrugBank:{drug['id']}", "source": "DrugBank", "source_version": "PrimeKG v2", "kinds": ["Drug"],
                "label_en": drug["name"], "label_vi": None, "synonyms_en": [], "synonyms_vi": [], "definition_en": None,
                "parents": [], "locator": {"file": "drugbank-drugs.csv", "id": drug["id"]}, "supports": ["label_en"],
            })
    return rows


def build_ncbi_taxonomy() -> list[dict]:
    snapshot = SOURCES / "ncbi-taxonomy.json"
    rows = []
    for query, identifiers in json.loads(snapshot.read_text(encoding="utf-8")).items():
        # Snapshot giữ cả truy vấn phân bậc, nhưng nhãn hiển thị chỉ là tên khoa học đã tra.
        matched = re.match(r'^"([^"\n]+)"\[Scientific Name\]', query)
        label = matched.group(1) if matched else query
        if len(identifiers) != 1:
            continue
        rows.append({"id": f"NCBITaxon:{identifiers[0]}", "source": "NCBI Taxonomy", "source_version": "local snapshot",
                     "kinds": ["Pathogen"], "label_en": label, "label_vi": None,
                     "synonyms_en": [], "synonyms_vi": [], "definition_en": None, "parents": [],
                     "locator": {"file": snapshot.name, "query": query}, "supports": ["label_en"]})
    return rows


def build_ilds() -> list[dict]:
    seed = json.loads(ILDS_TERMS.read_text(encoding="utf-8"))
    rows = []
    for term in seed["terms"]:
        slug = re.sub(r"[^a-z0-9]+", "_", normalize_name(term["label_en"])).strip("_")
        parent = term.get("parent")
        row = {
            "id": f"ILDS:{slug}", "source": "ILDS", "source_version": f"2016 (doi:{seed['doi']})", "kinds": [term["kind"]],
            "label_en": term["label_en"], "label_vi": None, "synonyms_en": term["synonyms_en"], "synonyms_vi": [],
            # định nghĩa ILDS không chép vào đây (bản quyền); locator trỏ tới bảng và trang để đọc bản gốc
            "definition_en": None,
            "parents": [f"ILDS:{re.sub(r'[^a-z0-9]+', '_', normalize_name(parent)).strip('_')}"] if parent else [],
            "locator": {"file": seed["file"], "table": term["table"], "section": term["section"], "page": term["page"]},
            "supports": ["label_en", "definition_en"],
        }
        if term.get("aspect"):
            row["aspect"] = term["aspect"]
        rows.append(row)
    return rows


def mark_ambiguous(rows: list[dict]) -> None:
    # cùng nguồn, cùng loại, cùng tên mà khác mã: bước tra cứu không được tự chọn một mã
    owners: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for row in rows:
        for name in names_of(row):
            for kind in row["kinds"]:
                owners[(row["source"], kind, name)].add(row["id"])
    for row in rows:
        row["ambiguous"] = any(len(owners[(row["source"], kind, name)]) > 1 for name in names_of(row) for kind in row["kinds"])


def names_of(row: dict) -> set[str]:
    texts = [row["label_en"], row["label_vi"], *row["synonyms_en"], *row["synonyms_vi"]]
    return {normalize_name(text) for text in texts if text}


def merge_duplicates(rows: list[dict]) -> list[dict]:
    """Một SCTID có thể nằm ở nhiều phụ lục (vd vừa finding vừa allergy): gộp loại, giữ locator đầu."""
    merged: dict[tuple[str, str], dict] = {}
    for row in rows:
        key = (row["source"], row["id"])
        if key in merged:
            merged[key]["kinds"] = sorted(set(merged[key]["kinds"]) | set(row["kinds"]))
        else:
            merged[key] = row
    return list(merged.values())


def check_snomed_with_vn_core(rows: list[dict]) -> dict:
    """Đối chiếu tên Việt đọc từ PDF/XLSX với bản đóng gói VN Core để phát hiện lỗi đọc bảng."""
    path = SNOMED_VN / "vn_core_snomed_supplement.full.json"
    if not path.exists():
        return {}
    vn_core = {concept["code"]: strip_tag(concept["designation"][0]["value"]) for concept in json.loads(path.read_text(encoding="utf-8"))["concept"]}
    snomed = [row for row in rows if row["source"] == "SNOMED_VN"]
    codes = {row["id"].split(":", 1)[1] for row in snomed}
    different = [(row["id"], row["label_vi"], vn_core[row["id"].split(":", 1)[1]]) for row in snomed
                 if row["id"].split(":", 1)[1] in vn_core and normalize_name(row["label_vi"] or "") != normalize_name(vn_core[row["id"].split(":", 1)[1]])]
    return {"vn_core_codes": len(vn_core), "parsed_codes": len(codes), "missing_in_parsed": len(set(vn_core) - codes),
            "label_vi_different": len(different), "examples": different[:8]}


def build() -> None:
    snomed_rows, snomed_files = build_snomed_vn()
    rows = merge_duplicates([*snomed_rows, *build_hpo(), *build_uberon(), *build_drugbank(), *build_ilds(), *build_ncbi_taxonomy()])
    mark_ambiguous(rows)
    REFERENCE_FILE.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    check = check_snomed_with_vn_core(rows)
    manifest = {
        "rows": len(rows),
        "by_source": dict(Counter(row["source"] for row in rows)),
        "snomed_by_hierarchy": dict(Counter(row["hierarchy"] for row in rows if row["source"] == "SNOMED_VN")),
        "files": {**{f"snomed_vn/{name}": digest for name, digest in snomed_files.items()},
                  "hp.obo": sha256(SOURCES / "hp.obo"), "uberon-basic.obo": sha256(SOURCES / "uberon-basic.obo"),
                  "ncbi-taxonomy.json": sha256(SOURCES / "ncbi-taxonomy.json"),
                  "drugbank-drugs.csv": sha256(SOURCES / "drugbank-drugs.csv"), "ilds-2016-terms.json": sha256(ILDS_TERMS)},
        "versions": {"HPO": obo_version(SOURCES / "hp.obo"), "UBERON": obo_version(SOURCES / "uberon-basic.obo")},
        "snomed_check": {key: value for key, value in check.items() if key != "examples"},
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    for example in check.get("examples", []):
        print("  khác VN Core:", example)


def search(text: str, kind: str, limit: int) -> None:
    rows = [json.loads(line) for line in REFERENCE_FILE.read_text(encoding="utf-8").splitlines()]
    for row in search_reference(build_reference_index(rows), rows, kind, text, limit=limit):
        locator = row["locator"]
        where = f"tr.{locator['page']}" if locator.get("page") else ""
        print(f"{row['source']:9} {row['id']:22} {row.get('hierarchy') or row.get('aspect') or '':24} "
              f"{row['label_vi'] or '-':40} | {row['label_en'] or '-'} {where}{' [mơ hồ]' if row['ambiguous'] else ''}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Reference Vocabulary: thuật ngữ từ nguồn chuẩn để tra cứu khi trích graph.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="Đọc SNOMED VN, HPO, UBERON, DrugBank, ILDS → graph_seed/reference/terms.jsonl (không dùng mạng)")
    find = commands.add_parser("search", help="Tra một thuật ngữ theo loại graph")
    find.add_argument("text")
    find.add_argument("--kind", required=True)
    find.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    if args.command == "build":
        build()
    else:
        search(args.text, args.kind, args.limit)


if __name__ == "__main__":
    main()
