import json
import logging
from collections import Counter
from typing import Any

from derma_shared.disease_concepts import get_concept_table

from evaluation.dataset.paths import LABEL_OVERRIDES, STEP1_SOURCE_CASES, STEP2_LABEL_MAP, read_jsonl, update_meta

logger = logging.getLogger(__name__)

def normalize_label(label: str) -> str:
    # SkinCAP viết "basal-cell-carcinoma" lẫn "basal cell carcinoma": gộp về một khoá
    return " ".join(label.replace("-", " ").replace("_", " ").split()).lower()


def build_label_map(labels: list[str], overrides: dict[str, Any]) -> dict[str, dict[str, Any]]:
    excluded = {normalize_label(x) for x in overrides.get("exclude", [])}
    aliases = {normalize_label(k): v for k, v in overrides.get("alias", {}).items()}
    spellings: dict[str, set[str]] = {}
    for label in labels:
        spellings.setdefault(normalize_label(label), set()).add(label)

    table = get_concept_table()
    out: dict[str, dict[str, Any]] = {}
    for key, variants in sorted(spellings.items()):
        if key in excluded:
            out[key] = {"query": None, "status": "excluded", "ids": []}
            continue

        ids = table.find_by_label(key)
        if not ids:
            ids = next((found for name in sorted(variants) if (found := table.find_by_label(name))), [])

        query = None
        via = "table"
        if not ids and key in aliases:
            query = aliases[key]
            names = [query] if isinstance(query, str) else query
            ids = [found for name in names if (found := table.find_by_name(name))]
            via = "alias"

        out[key] = {
            "query": query,
            "via": via,
            "status": "mapped" if ids else "not_found",
            "ids": sorted(set(ids)),
            "kg_names": sorted({concept.name_en for id_ in ids if (concept := table.get(id_))}),
        }
    return out


def run() -> None:
    cases = read_jsonl(STEP1_SOURCE_CASES)
    overrides = json.loads(LABEL_OVERRIDES.read_text(encoding="utf-8"))
    # phương án nhiễu của bộ C (CRAFT-MD) cũng cần id để so khi top-1 rơi vào chúng
    labels = [label for case in cases for label in [*case["labels"], *case["attributes"].get("distractors", [])]]
    label_map = build_label_map(labels, overrides)
    STEP2_LABEL_MAP.write_text(json.dumps(label_map, ensure_ascii=False, indent=2), encoding="utf-8")
    stats = dict(Counter(v["status"] for v in label_map.values()))
    # số nhãn chưa nói lên nhiều (nhãn hiếm chỉ 1 ca); đếm thêm số ca có nhãn chính map được theo nguồn
    mapped_cases = Counter(
        case["source"] for case in cases
        if case["labels"] and label_map[normalize_label(max(case["labels"], key=case["labels"].get))]["status"] == "mapped"
    )
    update_meta("step2_map_labels", {"labels": len(label_map), "by_status": stats, "cases_primary_mapped": dict(mapped_cases)})
    logger.info("bước 2: %d nhãn %s", len(label_map), stats)
