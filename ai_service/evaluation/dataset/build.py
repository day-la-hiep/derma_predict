import argparse
import logging
from functools import partial

from evaluation.dataset import step1_load_sources, step2_map_labels, step3_select_cases, step4_build_patients, step5_build_rubrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Dựng bộ test tiền chẩn đoán v3 theo từng bước")
    parser.add_argument("--step", default="all", help="all hoặc số bước 1..5")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--a-diseases", type=int, default=20, help="bộ A: số bệnh")
    parser.add_argument("--a-per-disease", type=int, default=5, help="bộ A: số ca mỗi bệnh")
    parser.add_argument("--b-per-disease", type=int, default=3, help="bộ B: số ca mỗi bệnh")
    parser.add_argument("--keep-selection", action="store_true", help="bước 3 giữ nguyên các ca đã chọn, chỉ dựng lại nhãn đúng")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    steps = {
        "1": step1_load_sources.run,
        "2": step2_map_labels.run,
        "3": step3_select_cases.relabel_selected if args.keep_selection else partial(
            step3_select_cases.run, seed=args.seed, a_diseases=args.a_diseases, a_per_disease=args.a_per_disease, b_per_disease=args.b_per_disease),
        "4": step4_build_patients.run,
        "5": step5_build_rubrics.run,
    }
    for key in (steps if args.step == "all" else [args.step]):
        steps[key]()


if __name__ == "__main__":
    main()
