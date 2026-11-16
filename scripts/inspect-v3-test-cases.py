import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "ai_service/data/evaluation/v3"


def validate(pack: dict[str, Any]) -> list[dict[str, Any]]:
    cases = pack["cases"]
    expected_ids = {f"V3-{number:03}" for number in range(1, 51)}
    actual_ids = [case["id"] for case in cases]
    if len(actual_ids) != 50 or set(actual_ids) != expected_ids:
        raise ValueError("Phải có đúng 50 case ID duy nhất từ V3-001 đến V3-050.")
    for case in cases:
        if case["priority"] not in {"P0", "P1", "P2"}:
            raise ValueError(f"Priority không hợp lệ: {case['id']}")
        if not case["title"] or not case["turns"] or not case["expect"]["required"]:
            raise ValueError(f"Thiếu title, turns hoặc expect: {case['id']}")
        for turn in case["turns"]:
            if not turn["user"].strip() or not turn["expect"]:
                raise ValueError(f"Thiếu input/expect của lượt: {case['id']}")
        if case.get("reference") and case["reference"] not in pack["references"]:
            raise ValueError(f"Reference không hợp lệ: {case['id']}")
    with (DATA / "results_template.csv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    if len(rows) != 50 or {row["case_id"] for row in rows} != expected_ids:
        raise ValueError("CSV kết quả không khớp 50 case trong JSON.")
    if any(row.get("status") != "not_run" or None in row for row in rows):
        raise ValueError("CSV mẫu phải có cột đúng định dạng và status not_run.")
    guide = (ROOT / "docs/benchmark/v3-manual-test-guide.md").read_text(encoding="utf-8")
    if any(f"### {case['id']} — {case['title']}" not in guide for case in cases):
        raise ValueError("Hướng dẫn Markdown thiếu ca trong JSON.")
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description="Kiểm tra cấu trúc/list/xem 50 ca test v3; không gọi model hoặc sửa dữ liệu.")
    parser.add_argument("--case", help="Ví dụ V3-001")
    parser.add_argument("--list", action="store_true", help="Liệt kê 50 ca")
    args = parser.parse_args()
    try:
        pack = json.loads((DATA / "manual_scenarios.json").read_text(encoding="utf-8"))
        cases = validate(pack)
        if args.case:
            selected = next((case for case in cases if case["id"] == args.case), None)
            if selected is None:
                parser.error(f"Không có case {args.case}.")
            print(json.dumps(selected, ensure_ascii=False, indent=2))
        elif args.list:
            for case in cases:
                print(f"{case['id']}\t{case['priority']}\t{case['group']}\t{case['title']}")
        else:
            print(f"Hợp lệ: {len(cases)} ca; JSON, CSV và danh mục Markdown khớp nhau.")
            print(json.dumps(dict(Counter(case["group"] for case in cases)), ensure_ascii=False))
            print("Đây chỉ là kiểm tra cấu trúc. Chưa chạy 50 kịch bản hoặc xác nhận nhãn lâm sàng.")
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"Lỗi bộ dữ liệu: {exc}\n")


if __name__ == "__main__":
    main()
