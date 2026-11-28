import json
from pathlib import Path
from typing import Any, Iterable

AI_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = AI_ROOT.parent

OUT_DIR = AI_ROOT / "data" / "evaluation" / "v3" / "testset"
MANUAL_SCENARIOS = AI_ROOT / "data" / "evaluation" / "v3" / "manual_scenarios.json"
LABEL_OVERRIDES = Path(__file__).with_name("label_overrides.json")

# Nguồn gom sẵn ở tmp (gitignore, giấy phép không cho đưa vào repo); pipeline chỉ đọc. Danh mục: SOURCES.md
SOURCES_DIR = REPO_ROOT / "tmp" / "skincare_dataset"
SCIN_DIR = SOURCES_DIR / "SCIN"
SKINCAP_DIR = SOURCES_DIR / "SkinCAP"
SKINCAP_CSV = "skincap_v240623.csv"
MEDIQ_CRAFT = SOURCES_DIR / "MediQ" / "all_craft_md.jsonl"
CRAFT_CSV = SOURCES_DIR / "CRAFT-MD" / "usmle_and_derm_dataset.csv"

# Thông tin trích nguồn ghi vào `source_ref` của từng ca để lần ngược về dòng gốc
SOURCE_INFO = {
    "scin": {"dataset": "SCIN (Ward et al., JAMA Netw Open 2024)", "url": "https://github.com/google-research-datasets/scin",
             "license": "SCIN Data Use License"},
    "skincap": {"dataset": "SkinCAP / SkinCaRe (Shen et al., arXiv 2405.18004)", "url": "https://huggingface.co/datasets/yuhos16/SkinCaRe",
                "license": "SkinCaRe Research Use Agreement: không phân phối lại"},
    "craft_md": {"dataset": "CRAFT-MD (Johri et al., Nat Med 2025) qua MediQ (Li et al., NeurIPS 2024)",
                 "url": "https://github.com/stellalisy/MediQ", "license": "MediQ CC BY 4.0; nội dung ca theo CRAFT-MD"},
}
SCIN_IMAGE_BASE = "https://storage.googleapis.com/dx-scin-public-data/"


def get_repo_path(path: Path) -> str:
    return str(path.relative_to(REPO_ROOT))

# Đầu ra từng bước: bước sau chỉ đọc file của bước trước, nên mở file ra là thấy dữ liệu đã biến đổi tới đâu
STEP1_SOURCE_CASES = OUT_DIR / "01_source_cases.jsonl"
STEP2_LABEL_MAP = OUT_DIR / "02_label_map.json"
STEP3_SELECTED = OUT_DIR / "03_selected.jsonl"
STEP4_CASES = OUT_DIR / "04_cases.jsonl"
STEP5_TESTSET = OUT_DIR / "testset.jsonl"
# id KG → nhóm bệnh SkinCAP (N1); runner tra nhóm cho cả bệnh hệ thống dự đoán
KG_GROUPS = OUT_DIR / "kg_groups.json"
META = OUT_DIR / "meta.json"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return len(rows)


def update_meta(step: str, stats: dict[str, Any]) -> None:
    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    meta[step] = stats
    META.parent.mkdir(parents=True, exist_ok=True)
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
