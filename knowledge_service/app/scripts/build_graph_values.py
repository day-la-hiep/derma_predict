import argparse
import csv
import hashlib
import io
import json
import time
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import httpx
from derma_shared.disease_concepts import DATA_PATH, exact_key, normalize_name

from app.pipeline.standard_graph.extract import TermIndex, validate_scope
from app.pipeline.standard_graph.schema import Scope, Vocabulary
from app.scripts.build_derma_ontology import OboTerm, parse_obo

SEED = Path(__file__).resolve().parents[2] / "graph_seed"
SOURCES = SEED / "sources"
HP_ID_KINDS = {"Symptom", "ClinicalSign", "SystemicFinding"}
ILDS_KINDS = {"Lesion", "Color", "Configuration", "Distribution"}
ILDS = "ILDS revised glossary 2016 (doi:10.1111/bjd.14419): ID nội bộ vì ILDS không cấp mã máy"
ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
ICD_FILES = ("10To11MapToOneCategory.txt", "11To10MapToOneCategory.txt")
# Nguồn tải về: tên file trong sources/ → (khoá nguồn, URL); xem sources/README.md
DOWNLOADS = {
    "hp.obo": ("HPO", "https://purl.obolibrary.org/obo/hp.obo"),
    "uberon-basic.obo": ("UBERON", "https://purl.obolibrary.org/obo/uberon/basic.obo"),
    "mondo.obo": ("MONDO", "https://purl.obolibrary.org/obo/mondo.obo"),
}
ICD_URL = "https://icdcdn.who.int/static/releasefiles/2026-01/mapping.zip"
PRIMEKG_NODES = SEED.parents[1] / "archive" / "core" / "graph_base" / "data" / "build" / "primekg" / "nodes.csv"


def sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def obo_version(path: Path) -> str:
    with path.open(encoding="utf-8") as source:
        for line in source:
            if line.startswith("data-version:"):
                return line.partition(":")[2].strip()
            if line.startswith("["):
                break
    raise ValueError(f"Nguồn thiếu data-version: {path}")


# ---------- fetch: bước duy nhất có mạng, ghi mọi nguồn vào sources/ ----------

def fetch(vocabulary_path: Path, primekg_nodes: Path, refresh: bool) -> dict:
    SOURCES.mkdir(exist_ok=True)
    today = date.today().isoformat()
    old = json.loads((SOURCES / "manifest.json").read_text()) if (SOURCES / "manifest.json").exists() else {}
    manifest: dict[str, dict] = {}
    with httpx.Client(timeout=120, follow_redirects=True, transport=httpx.HTTPTransport(retries=3)) as client:
        for name, (key, url) in DOWNLOADS.items():
            path = SOURCES / name
            if refresh or not path.exists():
                path.write_bytes(client.get(url).raise_for_status().content)
            manifest[key] = {"file": name, "url": url, "version": obo_version(path),
                             "retrieved": old.get(key, {}).get("retrieved", today) if not refresh else today}
        icd_dir = SOURCES / "icd10-who"
        if refresh or not all((icd_dir / f).exists() for f in ICD_FILES):
            icd_dir.mkdir(exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(client.get(ICD_URL).raise_for_status().content)) as archive:
                for member in archive.namelist():
                    if Path(member).name in ICD_FILES:
                        (icd_dir / Path(member).name).write_bytes(archive.read(member))
        for f in ICD_FILES:
            manifest[f"ICD10:{f}"] = {"file": f"icd10-who/{f}", "url": ICD_URL, "version": "WHO ICD-10 2019 / ICD-11 MMS 2026-01",
                                      "retrieved": old.get(f"ICD10:{f}", {}).get("retrieved", today)}
        # NCBI chỉ tra các tên tác nhân có trong bảng đầu vào; lưu kết quả để build không cần mạng
        queries = sorted({t["match"]["NCBITaxon"] for t in json.loads(vocabulary_path.read_text())["terms"] if "NCBITaxon" in t.get("match", {})})
        ncbi = {}
        for query in queries:
            time.sleep(0.4)  # E-utilities không key: tối đa 3 request/giây
            term = query if "[" in query else f'"{query}"[Scientific Name]'
            ncbi[query] = client.get(ESEARCH, params={"db": "taxonomy", "term": term, "retmode": "json"}).raise_for_status().json()["esearchresult"]["idlist"]
        (SOURCES / "ncbi-taxonomy.json").write_text(json.dumps(ncbi, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        manifest["NCBITaxon"] = {"file": "ncbi-taxonomy.json", "url": ESEARCH, "version": f"esearch {today}", "retrieved": today}
    # DrugBank: lấy từ nodes.csv của PrimeKG (Harvard Dataverse, CC0) đã build trong repo, chỉ giữ thuốc
    with primekg_nodes.open(encoding="utf-8", newline="") as source, (SOURCES / "drugbank-drugs.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["id", "name"])
        writer.writerows(sorted((r["id"], r["name"]) for r in csv.DictReader(source) if r["type"] == "drug" and r["source"] == "DrugBank"))
    manifest["DrugBank"] = {"file": "drugbank-drugs.csv", "url": "https://doi.org/10.7910/DVN/IXA7BM (PrimeKG v2, nodes type=drug)",
                            "version": "PrimeKG v2", "retrieved": today}
    for entry in manifest.values():
        entry["sha256"] = sha256(SOURCES / entry["file"])
        entry["bytes"] = (SOURCES / entry["file"]).stat().st_size
    (SOURCES / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return manifest


# ---------- build: chỉ đọc sources/ + file đầu vào, sinh graph-values.json ----------

def name_index(terms: dict[str, OboTerm]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for term in terms.values():
        for name in [term.name, *term.synonyms]:
            if name:
                out[normalize_name(name)].add(term.id)
    return out


class Ontology:
    def __init__(self, path: Path, prefix: str) -> None:
        self.terms = {k: t for k, t in parse_obo(path, prefix).items() if not t.obsolete}
        self.index = name_index(self.terms)

    def find(self, label: str) -> set[str]:
        return self.index.get(normalize_name(label), set())


def read_manifest() -> dict:
    manifest = json.loads((SOURCES / "manifest.json").read_text())
    # File nguồn phải đúng bản đã ghi trong manifest: build không lặng lẽ dùng bản khác
    if changed := [k for k, e in manifest.items() if not (SOURCES / e["file"]).exists() or sha256(SOURCES / e["file"]) != e["sha256"]]:
        raise SystemExit(f"Nguồn thiếu hoặc khác manifest: {changed}. Chạy `build_graph_values fetch` (xem graph_seed/sources/README.md).")
    return manifest


def read_drugs() -> dict[str, set[str]]:
    drugs: dict[str, set[str]] = defaultdict(set)
    with (SOURCES / "drugbank-drugs.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            drugs[row["name"].lower()].add(f"DrugBank:{row['id']}")
    return drugs


def resolve(terms: list[dict], manifest: dict, hpo: Ontology, uberon: Ontology) -> list[str]:
    errors: list[str] = []
    ncbi = json.loads((SOURCES / "ncbi-taxonomy.json").read_text())
    drugs = read_drugs()
    lookups = {
        "HPO": hpo.find, "UBERON": uberon.find, "DrugBank": lambda x: drugs.get(x.lower(), set()),
        "NCBITaxon": lambda x: {f"NCBITaxon:{i}" for i in ncbi[x]} if x in ncbi else None,
    }
    for term in terms:
        if not term.get("match"):
            term["standard_ids"] = []
            term["source"] = term.get("source") or (ILDS if term["kind"] in ILDS_KINDS else "Từ vựng nội bộ")
            continue
        (system, label), = term["match"].items()
        hits = lookups[system](label)
        if hits is None:
            errors.append(f"{term.get('id') or label}: '{label}' chưa có trong snapshot {system}, chạy `build_graph_values fetch`")
            continue
        if len(hits) != 1:
            # Không tự chọn khi 0 hoặc nhiều mã: người soạn đổi nhãn tra hoặc bỏ match (ID nội bộ)
            errors.append(f"{term.get('id') or label}: {system} '{label}' khớp {sorted(hits)}")
            continue
        code = next(iter(hits))
        term["standard_ids"] = [code]
        term["source"] = f"{system} {manifest[system]['version']}"
        if "id" not in term:
            if system != "HPO" or term["kind"] not in HP_ID_KINDS:
                errors.append(f"{label}: chỉ triệu chứng/dấu hiệu khớp HPO mới được lấy mã HPO làm ID")
                continue
            term["id"] = code
        elif term["id"].startswith("HP:") and term["id"] != code:
            errors.append(f"{term['id']}: ID là mã HPO nhưng nhãn '{label}' khớp {code}")
    return errors


def check_table(vocabulary: Vocabulary) -> list[str]:
    errors = []
    TermIndex(vocabulary)  # ID trùng, sai loại, tiền tố dành riêng
    by_id = {t.id: t for t in vocabulary.terms}
    names: dict[tuple[str, str], set[str]] = defaultdict(set)
    folded: dict[tuple[str, str], set[str]] = defaultdict(set)
    codes: dict[str, set[str]] = defaultdict(set)
    for t in vocabulary.terms:
        for name in (t.name_vi, t.name_en, *t.synonyms):
            names[t.kind, exact_key(name)].add(t.id)
            folded[t.kind, normalize_name(name)].add(t.id)
        for code in t.standard_ids:
            codes[code].add(t.id)
        if t.parent and (t.kind != "BodySite" or by_id.get(t.parent, t).kind != "BodySite" or t.parent not in by_id):
            errors.append(f"{t.id}: parent phải là BodySite có trong bảng")
    errors += [f"tên '{n}' ({k}) trỏ tới nhiều value {sorted(ids)}" for (k, n), ids in names.items() if len(ids) > 1]
    errors += [f"mã {c} gắn cho nhiều value {sorted(ids)}" for c, ids in codes.items() if len(ids) > 1]
    for (kind, name), ids in folded.items():
        if len(ids) > 1:
            # Lời kể gõ không dấu sẽ không tự chọn được giữa các value này; có dấu thì vẫn khớp đúng
            print(f"cảnh báo: '{name}' ({kind}) không dấu trùng {sorted(ids)}")
    for t in vocabulary.terms:
        seen, node = {t.id}, t
        while node.parent and node.parent in by_id:
            if node.parent in seen:
                errors.append(f"{t.id}: cây vị trí có chu trình")
                break
            seen.add(node.parent)
            node = by_id[node.parent]
    return errors


# ---------- catalog: bộ tham khảo đã chuẩn hoá để đề xuất value mới (standard_graph suggest) ----------

# HPO: cả nhánh Phenotypic abnormality vì triệu chứng toàn thân nằm rải khắp HPO; UBERON: vùng cơ thể + pheno_slim
HPO_ROOT = "HP:0000118"
UBERON_ROOT = "UBERON:0000475"
CATALOG_KINDS = {"HPO": sorted(HP_ID_KINDS | {"Lesion"}), "UBERON": ["BodySite"], "DrugBank": ["Drug"]}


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


def build_catalog() -> list[dict]:
    manifest = read_manifest()
    hpo, uberon = (Ontology(SOURCES / manifest[k]["file"], prefix) for k, prefix in (("HPO", "HP:"), ("UBERON", "UBERON:")))
    picked = [("HPO", hpo.terms[i]) for i in sorted(get_descendants(hpo.terms, HPO_ROOT) - {HPO_ROOT})]
    sites = get_descendants(uberon.terms, UBERON_ROOT) | {i for i, t in uberon.terms.items() if "pheno_slim" in t.subsets}
    picked += [("UBERON", uberon.terms[i]) for i in sorted(sites)]
    rows = [{"id": t.id, "source": src, "kinds": CATALOG_KINDS[src], "name": t.name,
             "synonyms": [n for n in dict.fromkeys(t.synonyms) if n != t.name], "parents": t.parents} for src, t in picked]
    with (SOURCES / "drugbank-drugs.csv").open(encoding="utf-8", newline="") as source:
        rows += [{"id": f"DrugBank:{r['id']}", "source": "DrugBank", "kinds": CATALOG_KINDS["DrugBank"], "name": r["name"],
                  "synonyms": [], "parents": []} for r in csv.DictReader(source)]
    # Tên chuẩn hoá trùng nhiều mã: giữ cả, đánh dấu để bước đề xuất không tự chọn
    owners: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        for name in (row["name"], *row["synonyms"]):
            owners[normalize_name(name)].add(row["id"])
    for row in rows:
        row["ambiguous"] = any(len(owners[normalize_name(n)]) > 1 for n in (row["name"], *row["synonyms"]))
    return rows


def read_icd10(mapping_dir: Path) -> tuple[set[str], dict[str, str]]:
    """Danh mục category ICD-10 WHO và ánh xạ ICD-11 → ICD-10, cùng lấy từ bộ mapping WHO."""
    def rows(name: str) -> list[list[str]]:
        with (mapping_dir / name).open(encoding="utf-8-sig") as source:
            return list(csv.reader(source, delimiter="\t"))[1:]
    categories = {r[2] for r in rows("10To11MapToOneCategory.txt") if r[0] == "category"}
    return categories, {r[1]: r[4] for r in rows("11To10MapToOneCategory.txt") if r[1] and r[4] in categories}


def keep_specific(codes: set[str]) -> list[str]:
    return sorted(c for c in codes if not any(o.startswith(c + ".") for o in codes))


def get_icd10(row: dict, mondo: Ontology, categories: set[str], map11: dict[str, str]) -> tuple[list[str], str, str]:
    """(mã, nguồn, equivalent|broader): mã tự động trước, không có thì mã gán tay `icd10_manual`."""
    codes, source = get_auto_icd10(row, mondo, categories, map11)
    if codes:
        return codes, source, "equivalent"
    if manual := row.get("icd10_manual"):
        if bad := [c for c in manual["codes"] if c not in categories]:
            raise ValueError(f'{row["concept_id"]}: mã gán tay {bad} không có trong danh mục ICD-10 WHO')
        return sorted(manual["codes"]), "gán tay theo danh mục ICD-10 WHO, chờ bác sĩ duyệt", manual["match"]
    return [], "", ""


def get_auto_icd10(row: dict, mondo: Ontology, categories: set[str], map11: dict[str, str]) -> tuple[list[str], str]:
    # Chỉ đọc MONDO đại diện: xref của thành viên gộp là mã của thể con (vd node 18056 là bullous lichen planus).
    # Đại diện = mã có tên trùng tên bệnh, không có thì mã cùng số với concept_id.
    named = [c for c in row.get("mondo", []) if c in mondo.terms and normalize_name(row["name_en"]) in
             {normalize_name(n) for n in (mondo.terms[c].name, *mondo.terms[c].synonyms)}]
    head = named[0] if len(named) == 1 else f'MONDO:{row["concept_id"].split("_")[0].zfill(7)}'
    refs = [ref for ref, equivalent in (mondo.terms[head].xrefs if head in mondo.terms else []) if equivalent]
    for system in ("ICD10WHO", "ICD10CM"):
        # Mã ICD-10-CM sâu hơn WHO (vd L01.03) không có trong danh mục: bỏ, không tự lên mã cha
        if codes := {r.split(":", 1)[1] for r in refs if r.startswith(system + ":")} & categories:
            return keep_specific(codes), f"MONDO {head} equivalentTo {system}"
    if codes := {map11[e.split()[0]] for e in row.get("icd11", []) if e.split()[0] in map11}:
        return keep_specific(codes), "WHO ICD-11→ICD-10 map 2026-01"
    return [], ""


def build_diseases(scope_path: Path, manual_path: Path, mondo: Ontology) -> tuple[list[str], list[dict], Counter]:
    diseases = validate_scope(Scope.model_validate_json(scope_path.read_bytes()))
    rows = {f'disease:{r["concept_id"]}': r for r in json.loads(DATA_PATH.read_text())["concepts"]}
    manual = json.loads(manual_path.read_text())["codes"]
    categories, map11 = read_icd10(SOURCES / "icd10-who")
    errors: list[str] = [f"{k}: mã gán tay cho bệnh ngoài scope" for k in manual.keys() - diseases.keys()]
    out, counts = [], Counter()
    for key, node in diseases.items():
        row = {**rows[key], "icd10_manual": manual.get(key)}
        errors += [f"{key}: mã MONDO {c} không có hoặc đã obsolete" for c in row.get("mondo", []) if c not in mondo.terms]
        try:
            codes, source, match = get_icd10(row, mondo, categories, map11)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if not codes:
            errors.append(f"{key} ({row['name_en']}): không có ICD-10 tự động, cần thêm vào disease-icd10-manual.json")
            continue
        parent = f'disease:{row["parent"]}' if row["parent"] and f'disease:{row["parent"]}' in diseases else None
        out.append({"id": key, "name_vi": node["name_vi"], "name_en": node["name_en"], "disease_kind": node["disease_kind"],
                    "synonyms": [*row["synonyms_vi"], *row["synonyms_en"]], "standard_ids": [f"ICD10:{c}" for c in codes],
                    "icd10_source": source, "icd10_match": match, "parent": parent})
        counts[f'{source.split(" ")[0]} {match}'] += 1
    return errors, out, counts


def dump(path: Path, table: dict) -> None:
    # Mỗi value/bệnh một dòng để duyệt bằng diff
    def rows(key: str) -> str:
        return ",\n".join("    " + json.dumps(t, ensure_ascii=False) for t in table[key])
    head = json.dumps({k: v for k, v in table.items() if k not in ("terms", "diseases")}, ensure_ascii=False, indent=2)[:-2]
    path.write_text(head + ',\n  "terms": [\n' + rows("terms") + '\n  ],\n  "diseases": [\n' + rows("diseases") + "\n  ]\n}\n", encoding="utf-8")


def build(vocabulary_path: Path, scope_path: Path, manual_path: Path, out: Path) -> None:
    manifest = read_manifest()
    table = json.loads(vocabulary_path.read_text(encoding="utf-8"))
    hpo, uberon, mondo = (Ontology(SOURCES / manifest[k]["file"], prefix) for k, prefix in (("HPO", "HP:"), ("UBERON", "UBERON:"), ("MONDO", "MONDO:")))
    errors = resolve(table["terms"], manifest, hpo, uberon)
    disease_errors, diseases, disease_counts = build_diseases(scope_path, manual_path, mondo)
    errors += disease_errors
    result = {"version": table["version"], "sources": manifest, "terms": table["terms"], "diseases": diseases}
    if not errors:
        errors = check_table(Vocabulary.model_validate(result))
    if errors:
        raise SystemExit("Bộ value chưa đạt, không ghi file:\n- " + "\n- ".join(errors))
    dump(out, result)
    counts = Counter((t["kind"], "chuẩn" if t["standard_ids"] else "nội bộ") for t in table["terms"])
    for (kind, mapping), n in sorted(counts.items()):
        print(f"{kind:22} {mapping:7} {n}")
    print(f"{out}: {len(table['terms'])} value, {len(diseases)} bệnh; ICD-10: {dict(disease_counts)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Bộ value graph: fetch tải nguồn vào graph_seed/sources/, build sinh graph_seed/graph-values.json (offline).")
    commands = parser.add_subparsers(dest="command", required=True)
    get = commands.add_parser("fetch", help="Tải nguồn còn thiếu, tra NCBI, xuất DrugBank từ PrimeKG, ghi manifest")
    get.add_argument("--vocabulary", type=Path, default=SEED / "vocabulary.json")
    get.add_argument("--primekg-nodes", type=Path, default=PRIMEKG_NODES)
    get.add_argument("--refresh", action="store_true", help="Tải lại cả file đã có (bản mới nhất của nguồn)")
    make = commands.add_parser("build", help="Tra mã, kiểm bảng, ghi graph-values.json; không dùng mạng")
    make.add_argument("--vocabulary", type=Path, default=SEED / "vocabulary.json")
    make.add_argument("--scope", type=Path, default=SEED / "scope-mvp-v1.json")
    make.add_argument("--icd10-manual", type=Path, default=SEED / "disease-icd10-manual.json")
    make.add_argument("--out", type=Path, default=SEED / "graph-values.json")
    commands.add_parser("catalog", help="Chuẩn hoá HPO/UBERON/DrugBank thành sources/catalog.jsonl cho bước đề xuất value")
    args = parser.parse_args()
    if args.command == "catalog":
        rows = build_catalog()
        (SOURCES / "catalog.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{SOURCES / 'catalog.jsonl'}: {len(rows)} term", dict(Counter(r["source"] for r in rows)),
              f"tên mơ hồ {sum(r['ambiguous'] for r in rows)}")
        return
    if args.command == "fetch":
        for key, entry in fetch(args.vocabulary, args.primekg_nodes, args.refresh).items():
            print(f"{key:40} {entry['version']:45} {entry['bytes']:>10} B")
    else:
        build(args.vocabulary, args.scope, args.icd10_manual, args.out)


if __name__ == "__main__":
    main()
