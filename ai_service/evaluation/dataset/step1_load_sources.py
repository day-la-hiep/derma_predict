import ast
import csv
import logging
from collections import Counter
from typing import Any

import re

from evaluation.dataset.paths import (
    CRAFT_CSV, MEDIQ_CRAFT, SCIN_DIR, SCIN_IMAGE_BASE, SKINCAP_CSV, SKINCAP_DIR, SOURCE_INFO, STEP1_SOURCE_CASES,
    get_repo_path, read_jsonl, update_meta, write_jsonl,
)

logger = logging.getLogger(__name__)

# Cột SCIN dạng cờ YES: tiền tố → tên nhóm trong record chung
SCIN_FLAG_GROUPS = {
    "textures_": "textures",
    "body_parts_": "body_parts",
    "condition_symptoms_": "symptoms",
    "other_symptoms_": "other_symptoms",
}
# Cột SkinCAP từ "Vesicle" tới "Cyst" là thuộc tính hình thái / màu sắc do người gán nhãn ghi (0/1)
SKINCAP_FIRST_ATTR, SKINCAP_LAST_ATTR = "Vesicle", "Cyst"


def get_scin_flags(row: dict[str, str], prefix: str) -> list[str]:
    return [key.removeprefix(prefix) for key, value in row.items() if key.startswith(prefix) and value == "YES"]


def load_scin() -> list[dict[str, Any]]:
    with open(SCIN_DIR / "scin_cases.csv", encoding="utf-8") as f:
        cases = {r["case_id"]: r for r in csv.DictReader(f)}
    with open(SCIN_DIR / "scin_labels.csv", encoding="utf-8") as f:
        labels = {r["case_id"]: r for r in csv.DictReader(f)}
    out: list[dict[str, Any]] = []
    for case_id, row in cases.items():
        label_row = labels.get(case_id, {})
        # weighted_skin_condition_label: chẩn đoán phân biệt gộp của các bác sĩ da liễu, trọng số theo độ tự tin, tổng = 1
        weights = ast.literal_eval(label_row.get("weighted_skin_condition_label") or "{}")
        out.append({
            "source": "scin",
            "source_id": case_id,
            "labels": {str(k): float(v) for k, v in weights.items()},
            "attributes": {
                "age_group": row["age_group"],
                "sex": row["sex_at_birth"],
                "duration": row["condition_duration"],
                **{group: get_scin_flags(row, prefix) for prefix, group in SCIN_FLAG_GROUPS.items()},
            },
            "images": [row[k] for k in ("image_1_path", "image_2_path", "image_3_path") if row.get(k)],
            "source_ref": {
                **SOURCE_INFO["scin"],
                "files": [get_repo_path(SCIN_DIR / "scin_cases.csv"), get_repo_path(SCIN_DIR / "scin_labels.csv")],
                "key": {"case_id": case_id},
                "image_urls": [SCIN_IMAGE_BASE + row[k] for k in ("image_1_path", "image_2_path", "image_3_path") if row.get(k)],
            },
        })
    return out


def load_skincap() -> list[dict[str, Any]]:
    with open(SKINCAP_DIR / SKINCAP_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    columns = list(rows[0].keys())
    attrs = columns[columns.index(SKINCAP_FIRST_ATTR): columns.index(SKINCAP_LAST_ATTR) + 1]
    return [{
        "source": "skincap",
        "source_ref": {
            **SOURCE_INFO["skincap"],
            "files": [get_repo_path(SKINCAP_DIR / SKINCAP_CSV)],
            "key": {"id": row["id"], "csv_row": i + 2},
            # ảnh gốc trước khi SkinCAP đổi tên: lần về Fitzpatrick17k / DDI
            "origin": {"dataset": row["source"], "file": row.get("ori_file_path", ""), "url": row.get("url", "")},
        },
        "source_id": row["id"],
        "labels": {row["disease"]: 1.0},
        "attributes": {
            "morphology": [a for a in attrs if row.get(a) == "1"],
            "excluded_by_annotator": row.get("Do not consider this image") == "1",
            "origin": row["source"],
            "malignant": row.get("malignant", ""),
            # nhóm bệnh do tác giả SkinCAP gán: dùng cho N1 (nhầm cùng nhóm hay khác nhóm)
            "group9": row.get("nine_partition_label", ""),
            "group3": row.get("three_partition_label", ""),
        },
        "images": [f"skincap/{row['skincap_file_path']}"],
    } for i, row in enumerate(rows)]


def normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def get_craft_case_ids() -> dict[str, dict[str, str]]:
    # MediQ không giữ case_id gốc: nối lại theo đầu vignette (đo 2026-11-21: 137/140 khớp đúng 1 ca)
    with open(CRAFT_CSV, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["category"] == "Dermatology"]
    return {normalize_text(r["case_vignette"])[:60]: {"case_id": r["case_id"], "dataset": r["dataset"]} for r in rows}


def load_craft_md() -> list[dict[str, Any]]:
    craft_ids = get_craft_case_ids()
    out: list[dict[str, Any]] = []
    for line_no, row in enumerate(read_jsonl(MEDIQ_CRAFT), start=1):
        upstream = craft_ids.get(normalize_text(" ".join(row["context"]))[:60])
        if upstream is None:
            logger.warning("craft_md id=%s: không nối được về case_id CRAFT-MD, chỉ trace được tới MediQ", row["id"])
        # 3 phương án sai của câu trắc nghiệm: bệnh "gần" do người ra đề chọn, dùng để đo nhầm lẫn ở bộ D
        distractors = [v for v in row["options"].values() if v != row["answer"]]
        out.append({
            "source": "craft_md",
            "source_id": str(row["id"]),
            "labels": {row["answer"]: 1.0},
            "attributes": {
                "age": row["patient"].get("age", ""),
                "sex": row["patient"].get("gender", ""),
                "facts_en": row["facts"],
                "distractors": distractors,
            },
            "images": [],
            "source_ref": {
                **SOURCE_INFO["craft_md"],
                "files": [get_repo_path(MEDIQ_CRAFT)],
                "key": {"id": row["id"], "line": line_no},
                "upstream": {"file": get_repo_path(CRAFT_CSV), **upstream} if upstream else None,
            },
        })
    return out


def run() -> None:
    rows = [*load_scin(), *load_skincap(), *load_craft_md()]
    n = write_jsonl(STEP1_SOURCE_CASES, rows)
    stats = dict(Counter(r["source"] for r in rows))
    update_meta("step1_load_sources", {"total": n, "by_source": stats})
    logger.info("bước 1: %d ca thô %s", n, stats)
