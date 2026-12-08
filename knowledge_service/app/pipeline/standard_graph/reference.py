import difflib
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from derma_shared.disease_concepts import exact_key, normalize_name

REFERENCE_DIR = Path(__file__).resolve().parents[3] / "graph_seed" / "reference"
REFERENCE_FILE = REFERENCE_DIR / "terms.jsonl"

ReferenceIndex = dict[str, dict[str, dict[str, set[int]]]]


def read_reference(path: Path = REFERENCE_FILE) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"Thiếu {path}: chạy build_reference build trước")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@lru_cache(maxsize=1)
def load_reference() -> tuple[list[dict], ReferenceIndex]:
    # ~100k dòng, nạp mất vài giây: giữ trong bộ nhớ tiến trình, dùng chung cho API và bước đề xuất
    rows = read_reference()
    return rows, build_reference_index(rows)


@lru_cache(maxsize=1)
def load_reference_by_id() -> dict[str, dict]:
    rows, _ = load_reference()
    return {row["id"]: row for row in rows}


def build_reference_index(rows: list[dict]) -> ReferenceIndex:
    """Loại graph → {"exact": tên giữ dấu, "loose": tên bỏ dấu} → vị trí dòng."""
    index: ReferenceIndex = defaultdict(lambda: {"exact": defaultdict(set), "loose": defaultdict(set)})
    for position, row in enumerate(rows):
        texts = [row["label_vi"], row["label_en"], *row["synonyms_vi"], *row["synonyms_en"]]
        for text in filter(None, texts):
            for kind in row["kinds"]:
                index[kind]["exact"][exact_key(text)].add(position)
                index[kind]["loose"][normalize_name(text)].add(position)
    return index


def search_reference(index: ReferenceIndex, rows: list[dict], kind: str, text: str, *, limit: int = 10) -> list[dict]:
    """Tra theo thứ tự giữ dấu → bỏ dấu → gần đúng; giữ dấu trước vì bỏ dấu gộp "mông" với "móng"."""
    names = index.get(kind)
    if not names:
        return []
    # Cùng mức khớp thì ưu tiên nền ILDS cho hình thái; nguồn khác vẫn bổ sung phần thiếu.
    def source_order(position: int) -> tuple[bool, int]:
        return (kind in ("Lesion", "Descriptor") and rows[position]["source"] != "ILDS", position)

    ranked: list[int] = sorted(names["exact"].get(exact_key(text), ()), key=source_order)
    loose = normalize_name(text)
    ranked += sorted(names["loose"].get(loose, ()), key=source_order)
    for close in difflib.get_close_matches(loose, names["loose"].keys(), n=limit, cutoff=0.8):
        ranked += sorted(names["loose"][close])
    # tên chuẩn hay có tiền tố ("Cấu trúc da mặt", "Dấu hiệu Nikolsky"): tìm tên chứa nguyên cụm, tên ngắn trước
    if loose and len(dict.fromkeys(ranked)) < limit:
        containing = sorted((name for name in names["loose"] if f" {loose} " in f" {name} "), key=len)[:limit]
        for name in containing:
            ranked += sorted(names["loose"][name])
    return [rows[position] for position in dict.fromkeys(ranked)][:limit]
