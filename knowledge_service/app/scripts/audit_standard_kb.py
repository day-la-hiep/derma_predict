"""Đối chiếu bộ value của KB với các snapshot ontology đã tải."""
import argparse
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re

from derma_shared.disease_concepts import DATA_PATH, normalize_name

from app.pipeline.standard_kb.extract import TermIndex, validate_scope
from app.pipeline.standard_kb.schema import Scope, Vocabulary
from app.scripts.build_derma_ontology import OboTerm, parse_obo

# Chỉ dò trên ontology phù hợp với loại node. Một số loại cần bộ chuẩn khác.
TERM_SOURCE = {
    "KBSymptom": "HPO", "KBLesion": "HPO", "KBClinicalSign": "HPO", "KBSystemicFinding": "HPO",
    "KBCourse": "HPO", "KBBodySite": "UBERON",
}
COMPOSITE = re.compile(r"/|\b(?:or|and|history|tendency|influenced)\b", re.IGNORECASE)


def source_metadata(path: Path, url: str) -> dict[str, str]:
    with path.open("rb") as source:
        checksum = file_digest(source, "sha256").hexdigest()
    version = ""
    with path.open(encoding="utf-8") as source:
        for line in source:
            if line.startswith("data-version:"):
                version = line.partition(":")[2].strip()
                break
            if line.startswith("["):
                break
    if not version:
        raise ValueError(f"Nguồn thiếu phiên bản: {path}")
    return {"version": version, "sha256": checksum, "url": url}


def name_index(terms: dict[str, OboTerm]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for term in terms.values():
        for name in [term.name, *term.synonyms]:
            if name:
                out[normalize_name(name)].add(term.id)
    return out


def audit(args: argparse.Namespace) -> dict:
    scope_bytes, vocabulary_bytes = args.scope.read_bytes(), args.vocabulary.read_bytes()
    scope = Scope.model_validate_json(scope_bytes)
    diseases = validate_scope(scope)
    vocabulary = Vocabulary.model_validate_json(vocabulary_bytes)
    TermIndex(vocabulary)
    sources = {}
    ontologies = {}
    indexes = {}
    for key, path, prefix, url in (
        ("HPO", args.hpo, "HP:", "https://purl.obolibrary.org/obo/hp.obo"),
        ("UBERON", args.uberon, "UBERON:", "https://purl.obolibrary.org/obo/uberon/basic.obo"),
        ("MONDO", args.mondo, "MONDO:", "https://purl.obolibrary.org/obo/mondo.obo"),
    ):
        sources[key] = source_metadata(path, url)
        ontologies[key] = {ident: t for ident, t in parse_obo(path, prefix).items() if not t.obsolete}
        indexes[key] = name_index(ontologies[key])

    existing = {f'disease:{r["concept_id"]}': r for r in json.loads(DATA_PATH.read_text())["concepts"]}
    results = []
    for disease_id, disease in diseases.items():
        ids = set(existing[disease_id].get("mondo", []))
        current = ids & ontologies["MONDO"].keys()
        results.append({
            **disease, "source": "MONDO",
            "status": ("group_mapping" if disease["disease_kind"] == "group" else
                       "xref_candidate" if current else "no_verified_code"),
            "candidates": [{"id": key, "label": ontologies["MONDO"][key].name} for key in sorted(current)],
            "missing_or_obsolete": sorted(ids - current),
        })

    for term in vocabulary.terms:
        key = TERM_SOURCE.get(term.kind)
        if key is None:
            status, hits = "needs_source_or_local_definition", set()
        elif term.id in ontologies[key] and term.id in indexes[key].get(normalize_name(term.name_en), set()):
            status, hits = "id_label_verified", {term.id}
        elif COMPOSITE.search(term.name_en):
            status, hits = "review_compound_value", set()
        else:
            hits = indexes[key].get(normalize_name(term.name_en), set())
            status = "label_candidate" if len(hits) == 1 else ("ambiguous" if hits else "no_label_match")
        matches = [{"id": code, "label": ontologies[key][code].name} for code in sorted(hits)] if key else []
        results.append({
            "id": term.id, "kind": term.kind, "name_en": term.name_en, "name_vi": term.name_vi,
            "source": key, "status": status, "candidates": matches,
        })
    return {
        "scope_version": scope.version, "vocabulary_version": vocabulary.version,
        "scope_sha256": sha256(scope_bytes).hexdigest(), "vocabulary_sha256": sha256(vocabulary_bytes).hexdigest(),
        "sources": sources, "status": "draft", "counts": dict(Counter(row["status"] for row in results)),
        "values": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("scope", "vocabulary", "hpo", "uberon", "mondo", "out"):
        parser.add_argument(f"--{path}", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args)
    with args.out.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
    print(result["counts"])


if __name__ == "__main__":
    main()
