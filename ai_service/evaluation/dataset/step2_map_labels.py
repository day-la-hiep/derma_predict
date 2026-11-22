import asyncio
import json
import logging
from collections import Counter
from typing import Any

from derma_shared.disease_concepts import get_concept_table

from app.deps import get_knowledge_client
from evaluation.dataset.paths import LABEL_OVERRIDES, STEP1_SOURCE_CASES, STEP2_LABEL_MAP, read_jsonl, update_meta

logger = logging.getLogger(__name__)

# endpoint /internal/kg/disease-ids nhận tối đa 10 tên mỗi lần
LOOKUP_BATCH = 10


def get_swapped_name(name: str) -> str | None:
    """"atopic dermatitis" → "dermatitis, atopic": PrimeKG hay đặt tên đảo từ, là node khác với tên thường (đo: 673 tên dạng này)."""
    words = name.replace(" (disease)", "").split()
    return f"{words[-1]}, {' '.join(words[:-1])}" if len(words) >= 2 and "," not in name else None


def normalize_label(label: str) -> str:
    # SkinCAP viết "basal-cell-carcinoma" lẫn "basal cell carcinoma": gộp về một khoá
    return " ".join(label.replace("-", " ").replace("_", " ").split()).lower()


async def lookup_ids(queries: list[str]) -> dict[str, list[str]]:
    kc = get_knowledge_client()
    found: dict[str, list[str]] = {}
    for i in range(0, len(queries), LOOKUP_BATCH):
        found |= await kc.get_disease_ids(queries[i: i + LOOKUP_BATCH])
    return found


async def lookup_info(ids: list[str]) -> dict[str, dict[str, Any]]:
    kc = get_knowledge_client()
    info: dict[str, dict[str, Any]] = {}
    for i in range(0, len(ids), 100):
        info |= await kc.get_disease_info(ids[i: i + 100])
    return info


async def build_label_map(labels: list[str], overrides: dict[str, Any]) -> dict[str, dict[str, Any]]:
    excluded = {normalize_label(x) for x in overrides.get("exclude", [])}
    aliases = {normalize_label(k): v for k, v in overrides.get("alias", {}).items()}
    spellings: dict[str, set[str]] = {}
    for label in labels:
        spellings.setdefault(normalize_label(label), set()).add(label)
    keys = sorted(spellings)
    # bảng bệnh chuẩn (đã kiểm theo MONDO / ICD-11) là nguồn chính; chỉ nhãn chưa có trong bảng mới tra tên qua knowledge
    table = get_concept_table()
    in_table = {key: found for key in keys if key not in excluded
                if (found := table.find_by_label(key) or next((f for s in spellings[key] if (f := table.find_by_label(s))), []))}
    # tra bằng cả cách viết gốc: KG giữ gạch nối ("Stevens-Johnson syndrome"), khoá đã chuẩn hoá thì mất
    queries = {key: aliases.get(key, sorted(spellings[key] | {key})) for key in keys if key not in excluded and key not in in_table}
    # alias có thể là danh sách tên (nhãn rộng như "tinea" ứng với vài bệnh trong KG)
    flat = sorted({q for value in queries.values() for q in ([value] if isinstance(value, str) else value)})
    ids_by_query = await lookup_ids(flat)
    # vòng 2: biến thể đảo từ của tên đã tra và tên node tìm được, để gold gồm cả node trùng nghĩa
    # (đo 2026-11-21: gold "Eczema" chỉ có `atopic eczema`, hệ thống lại dự đoán `dermatitis, atopic` → bị tính trượt oan)
    first_info = await lookup_info(sorted({i for ids in ids_by_query.values() for i in ids}))
    swapped = {s for name in [*flat, *(v["name"] for v in first_info.values())] if (s := get_swapped_name(name))} - set(ids_by_query)
    ids_by_query |= await lookup_ids(sorted(swapped))
    info = await lookup_info(sorted({i for ids in ids_by_query.values() for i in ids} | {i for ids in in_table.values() for i in ids}))
    out: dict[str, dict[str, Any]] = {}
    looked_up: list[str] = []
    for key in keys:
        if key in excluded:
            out[key] = {"query": None, "status": "excluded", "ids": []}
            continue
        if key in in_table:
            ids = sorted(in_table[key])
            out[key] = {"query": None, "via": "table", "status": "mapped", "ids": ids,
                        "kg_names": sorted(c.name_en for i in ids if (c := table.get(i))),
                        "book_mentions": max((info.get(i, {}).get("book_mentions", 0) for i in ids), default=0)}
            continue
        names = [queries[key]] if isinstance(queries[key], str) else queries[key]
        found = {i for name in names for i in ids_by_query.get(name, [])}
        variants = [s for name in [*names, *(first_info[i]["name"] for i in found if i in first_info)] if (s := get_swapped_name(name))]
        # chỉ nhận node có tên đúng bằng biến thể: biến thể không có thật thì knowledge rơi về tra gần đúng, ra bệnh khác
        # (đo: "simplex, purpura" kéo theo pigmented purpuric eruption)
        exact = {i for name in variants for i in ids_by_query.get(name, []) if info.get(i, {}).get("name", "").lower() == name.lower()}
        ids = sorted(found | exact)
        # chỉ giữ nút thuộc tập da liễu: hypothesize lọc derma nên nút ngoài tập không bao giờ được dự đoán
        derma = [i for i in ids if info.get(i, {}).get("derma")]
        status = "mapped" if derma else "not_derma" if ids else "not_found"
        if derma:
            looked_up.append(key)
        out[key] = {
            # via: alias viết tay hay tra tên gần đúng (lookup); id quy về concept để khớp cách chấm
            "query": queries[key], "via": "alias" if key in aliases else "lookup", "status": status,
            "ids": sorted({table.resolve(i) for i in derma}),
            "kg_names": sorted({info[i]["name"] for i in derma}),
            "book_mentions": max((info[i].get("book_mentions", 0) for i in derma), default=0),
        }
    if looked_up:
        # tra gần đúng từng map nhầm (milia → miliaria, morphea → morpheaform BCC): nhãn dùng làm gold phải đưa vào bảng bệnh chuẩn
        logger.warning("%d nhãn chưa có trong bảng bệnh chuẩn, map bằng tra tên gần đúng (via=lookup), vd %s", len(looked_up), looked_up[:10])
    return out


def run() -> None:
    cases = read_jsonl(STEP1_SOURCE_CASES)
    overrides = json.loads(LABEL_OVERRIDES.read_text(encoding="utf-8"))
    # phương án nhiễu của bộ C (CRAFT-MD) cũng cần id để so khi top-1 rơi vào chúng
    labels = [label for case in cases for label in [*case["labels"], *case["attributes"].get("distractors", [])]]
    label_map = asyncio.run(build_label_map(labels, overrides))
    STEP2_LABEL_MAP.write_text(json.dumps(label_map, ensure_ascii=False, indent=2), encoding="utf-8")
    stats = dict(Counter(v["status"] for v in label_map.values()))
    # số nhãn chưa nói lên nhiều (nhãn hiếm chỉ 1 ca); đếm thêm số ca có nhãn chính map được theo nguồn
    mapped_cases = Counter(
        case["source"] for case in cases
        if case["labels"] and label_map[normalize_label(max(case["labels"], key=case["labels"].get))]["status"] == "mapped"
    )
    update_meta("step2_map_labels", {"labels": len(label_map), "by_status": stats, "cases_primary_mapped": dict(mapped_cases)})
    logger.info("bước 2: %d nhãn %s", len(label_map), stats)
