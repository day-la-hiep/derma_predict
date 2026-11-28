import json
import logging
import random
from collections import Counter, defaultdict
from typing import Any

from evaluation.dataset.paths import STEP1_SOURCE_CASES, STEP2_LABEL_MAP, STEP3_SELECTED, read_jsonl, update_meta, write_jsonl
from evaluation.dataset.step2_map_labels import normalize_label

logger = logging.getLogger(__name__)

# A = ảnh + lời kể (SCIN, SkinCAP), C = phân biệt (CRAFT-MD có bệnh dễ nhầm); B = hành vi, nạp ở bước 5
SET_BY_SOURCE = {"scin": "A", "skincap": "A", "craft_md": "C"}
SCIN_MIN_PRIMARY_WEIGHT = 0.5
SCIN_MIN_INFO = 3
SKINCAP_MIN_MORPHOLOGY = 2
# các ô "không có triệu chứng" là thông tin phủ định, không giúp gợi ý bệnh nên không tính vào số thông tin tự khai
SCIN_EMPTY_FLAGS = {"no_relevant_experience", "no_relevant_symptoms"}
SCIN_UNKNOWN_DURATION = {"", "UNKNOWN"}
# chia bệnh SkinCAP theo nhóm của tác giả: lấy top theo số ca sẽ toàn bệnh viêm, thiếu ca ác tính cho N2
SKINCAP_DISEASES_BY_GROUP = {"non-neoplastic": 12, "benign": 4, "malignant": 4}


def build_gold_label(label: str, label_map: dict[str, Any], weight: float | None = None) -> dict[str, Any]:
    key = normalize_label(label)
    entry = label_map[key]
    gold = {"label": label.strip(), "key": key, "status": entry["status"], "ids": entry.get("ids", []),
            "kg_query": entry.get("query"), "kg_names": entry.get("kg_names", []), "via": entry.get("via")}
    return gold if weight is None else {**gold, "weight": weight}


def get_drop_reason(case: dict[str, Any], label_map: dict[str, Any]) -> str | None:
    if not case["labels"]:
        return "không có nhãn"
    primary, weight = max(case["labels"].items(), key=lambda kv: kv[1])
    status = label_map[normalize_label(primary)]["status"]
    if status != "mapped":
        return f"nhãn chính {status}"
    attrs = case["attributes"]
    if case["source"] == "scin":
        if weight < SCIN_MIN_PRIMARY_WEIGHT:
            return "nhãn chính trọng số < 0.5"
        if attrs["duration"] in SCIN_UNKNOWN_DURATION:
            return "không có thời gian"
        info = [x for group in ("textures", "body_parts", "symptoms", "other_symptoms") for x in attrs[group] if x not in SCIN_EMPTY_FLAGS]
        if len(info) < SCIN_MIN_INFO:
            return "ít hơn 3 thông tin tự khai"
    if case["source"] == "skincap":
        if attrs["excluded_by_annotator"]:
            return "người gán nhãn loại ảnh"
        if len(attrs["morphology"]) < SKINCAP_MIN_MORPHOLOGY:
            return "ít hơn 2 thuộc tính hình thái"
        if attrs["group3"] not in SKINCAP_DISEASES_BY_GROUP:
            return "không có nhóm bệnh"
    return None


def build_selected(case: dict[str, Any], label_map: dict[str, Any]) -> dict[str, Any]:
    primary = max(case["labels"], key=case["labels"].get)
    gold: dict[str, Any] = {"primary": build_gold_label(primary, label_map)}
    if case["source"] == "scin":
        # giữ cả nhãn không map được để trace; khi chấm chỉ dùng nhãn có ids
        gold["differential"] = [build_gold_label(k, label_map, w) for k, w in sorted(case["labels"].items(), key=lambda kv: -kv[1])]
    if case["source"] == "craft_md":
        gold["distractors"] = [build_gold_label(x, label_map) for x in case["attributes"]["distractors"]]
    return {"id": f"{SET_BY_SOURCE[case['source']]}-{case['source']}-{case['source_id']}", "set": SET_BY_SOURCE[case["source"]], **case, "gold": gold}


def get_disease_key(case: dict[str, Any]) -> str:
    # gộp theo id KG: "eczema" và "atopic dermatitis" cùng ra atopic eczema thì là một bệnh
    return ",".join(case["gold"]["primary"]["ids"])


def pick_balanced(cases: list[dict[str, Any]], n_diseases: int, per_disease: int, rng: random.Random) -> list[dict[str, Any]]:
    by_disease: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        by_disease[get_disease_key(case)].append(case)
    # bệnh nhiều ca trước (gần phân bố người dùng thật); hoà thì theo khoá để chạy lại ra cùng kết quả
    ranked = sorted((k for k, v in by_disease.items() if len(v) >= per_disease), key=lambda k: (-len(by_disease[k]), k))
    picked: list[dict[str, Any]] = []
    for key in ranked[:n_diseases]:
        picked += rng.sample(sorted(by_disease[key], key=lambda c: c["id"]), per_disease)
    if len(ranked) < n_diseases:
        logger.warning("chỉ có %d bệnh đủ %d ca, cần %d", len(ranked), per_disease, n_diseases)
    return picked


def relabel_selected() -> None:
    """Giữ nguyên các ca đã chọn, chỉ dựng lại nhãn đúng theo label map mới: đổi bảng bệnh chuẩn mà không đổi bộ ca (so được với run cũ)."""
    label_map = json.loads(STEP2_LABEL_MAP.read_text(encoding="utf-8"))
    selected = [build_selected(case, label_map) for case in read_jsonl(STEP3_SELECTED)]
    write_jsonl(STEP3_SELECTED, selected)
    unmapped = [c["id"] for c in selected if c["gold"]["primary"]["status"] != "mapped"]
    if unmapped:
        logger.warning("bước 3 (giữ ca): %d ca không còn nhãn đúng map được, bị loại khi chấm: %s", len(unmapped), unmapped)
    logger.info("bước 3 (giữ ca): dựng lại nhãn đúng cho %d ca", len(selected))


def run(seed: int = 42, a_diseases: int = 20, a_per_disease: int = 5, b_per_disease: int = 3) -> None:
    rng = random.Random(seed)
    cases = read_jsonl(STEP1_SOURCE_CASES)
    label_map = json.loads(STEP2_LABEL_MAP.read_text(encoding="utf-8"))
    dropped: dict[str, Counter[str]] = defaultdict(Counter)
    eligible: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        reason = get_drop_reason(case, label_map)
        if reason:
            dropped[case["source"]][reason] += 1
        else:
            eligible[case["source"]].append(build_selected(case, label_map))
    selected = pick_balanced(eligible["scin"], a_diseases, a_per_disease, rng)
    for group, n in SKINCAP_DISEASES_BY_GROUP.items():
        pool = [c for c in eligible["skincap"] if c["attributes"]["group3"] == group]
        selected += pick_balanced(pool, n, b_per_disease, rng)
    # CRAFT-MD: mỗi bệnh thường chỉ 1 ca nên lấy hết, không cân bằng
    selected += sorted(eligible["craft_md"], key=lambda c: int(c["source_id"]))
    n = write_jsonl(STEP3_SELECTED, selected)
    diseases = {s: dict(Counter(c["gold"]["primary"]["label"] for c in selected if c["source"] == s)) for s in SET_BY_SOURCE}
    update_meta("step3_select_cases", {
        "params": {"seed": seed, "a_diseases": a_diseases, "a_per_disease": a_per_disease, "b_per_disease": b_per_disease,
                   "b_diseases_by_group": SKINCAP_DISEASES_BY_GROUP},
        "dropped": {k: dict(v) for k, v in dropped.items()},
        "eligible": {k: len(v) for k, v in eligible.items()},
        "selected": dict(Counter(c["set"] for c in selected)),
        "selected_diseases": diseases,
    })
    logger.info("bước 3: chọn %d ca %s", n, dict(Counter(c["set"] for c in selected)))
