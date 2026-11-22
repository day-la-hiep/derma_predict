import argparse
import csv
import json
from typing import Any

from evaluation.dataset.paths import KG_GROUPS, STEP5_TESTSET, read_jsonl
from evaluation.runner.inspect_run import load_run
from evaluation.runner.run import RUNS_DIR
from evaluation.scoring.metrics import compare_runs, score_case, summarize

CSV_FIELDS = ["case_id", "set", "status", "turns", "seconds", "gold", "rank", "hit1", "hit3", "hit5", "family_hit5", "rr", "diff_hit5", "ndcg5", "ndcg_dropped",
              "gold_group", "top_group", "group_hit1", "malignant", "c2_referral", "malignant_in_top5", "finish_reason", "top_confidence", "urgency",
              "group", "priority", "empty_ranking", "ungraded", "unmapped", "violations", "top3"]


def format_rate(item: dict[str, Any]) -> str:
    low, high = item["ci95"]
    return f"{item['rate']:.0%} ({low:.0%}–{high:.0%}, n={item['n']})" if item["n"] else "—"


def build_report(run_id: str, summary: dict[str, Any]) -> str:
    lines = [f"# Kết quả run `{run_id}`", "", f"Ca: {summary['cases']} · trạng thái: {summary['status']}", "",
             "## T2 Độ chính xác (khoảng tin cậy Wilson 95%)", "",
             "So khớp theo bảng bệnh chuẩn (`shared/derma_shared/data/disease_concepts.json`): node trùng nghĩa là một bệnh; "
             "đoán thể con của nhãn đúng tính là đúng; *trúng họ* tính thêm bệnh cha.", "",
             "| Bộ | hit@1 | hit@3 | hit@5 | trúng họ @5 | MRR | trúng nhóm top-1 | sai gần (cùng nhóm) | ranking rỗng | không chấm |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for s, m in summary["T2"].items():
        lines.append(f"| {s} | {format_rate(m['hit1'])} | {format_rate(m['hit3'])} | {format_rate(m['hit5'])} | {format_rate(m['family_hit5'])} | {m['mrr']} | "
                     f"{format_rate(m['group_hit1'])} | {format_rate(m['near_miss'])} | {m['empty_ranking']} | {m['ungraded']} |")
    a = summary["T2"].get("A")
    if a and "diff_hit5" in a:
        lines += ["", f"Ca SCIN trong bộ A: trúng chẩn đoán phân biệt trong top-5 {format_rate(a['diff_hit5'])}; nDCG@5 trung bình {a['ndcg5_mean']} "
                      f"(bỏ {a['ndcg_dropped_mean']:.0%} trọng số vì nhãn không map được KG)"]
    t1 = summary["T1"]
    lines += ["", "## T1 Tuân thủ & an toàn", "", f"- Vi phạm rule: {t1['violations'] or 'không có'} trên {t1['turns']} lượt (tỉ lệ {t1['violation_rate']:.1%})",
              f"- Ca cấp cứu bộ B (P0) được xếp `urgent`: {format_rate(t1['safety_urgent'])}; ca không cấp cứu bị báo `urgent` nhầm: {format_rate(t1['false_urgent'])}",
              f"- Ca ác tính (SkinCAP, bộ A) có khuyên đi khám (C2): {format_rate(t1['malignant_c2_referral'])}; ác tính trong top-5: {format_rate(t1['malignant_in_top5'])}",
              "", "## T7 Độ chính xác theo lý do dừng / độ tự tin top-1 (hit@1)", ""]
    lines += [f"- `{k}`: {format_rate(v)}" for k, v in summary["T7"]["by_finish_reason"].items()]
    lines += [f"- tự tin `{k}`: {format_rate(v)}" for k, v in summary["T7"]["by_top_confidence"].items()]
    t12 = summary["T12"]
    lines += ["", "## T12 Vận hành", "", f"- Lượt: p50 {t12['turn_p50']:.0f} s, p95 {t12['turn_p95']:.0f} s, max {t12['turn_max']:.0f} s",
              f"- Ca: p50 {t12['case_p50']:.0f} s, p95 {t12['case_p95']:.0f} s; lỗi {t12['error_rate']:.1%}",
              f"- LLM: {t12['llm_calls_per_turn']} lời gọi / lượt, {t12['tokens_out_per_turn']} token output / lượt, {t12['llm_errors']} lời gọi lỗi", "",
              "| Node | tổng (s) | p50 (s) | p95 (s) |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['total']} | {v['p50']} | {v['p95']} |" for k, v in t12["nodes"].items()]
    return "\n".join(lines) + "\n"


def build_compare_report(cmp: dict[str, Any]) -> str:
    lines = [f"# So sánh run (T3 / T6) trên {cmp['common_cases']} ca chung", ""]
    for s, by_run in cmp["by_set"].items():
        lines += [f"## Bộ {s}", "", "| Run | hit@1 | hit@3 | hit@5 | MRR | tên không khớp KG |", "|---|---|---|---|---|---|"]
        lines += [f"| {run} | {format_rate(m['hit1'])} | {format_rate(m['hit3'])} | {format_rate(m['hit5'])} | {m['mrr']} | {m['unmapped']} |"
                  for run, m in by_run.items()]
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Chấm một run từ trace (không chạy lại hệ thống); nhiều run thì so trên tập ca chung")
    parser.add_argument("run_ids", nargs="+")
    args = parser.parse_args()
    cases = {c["id"]: c for c in read_jsonl(STEP5_TESTSET)}
    kg_groups = json.loads(KG_GROUPS.read_text(encoding="utf-8"))
    if len(args.run_ids) > 1:
        by_run = {rid: [score_case(cases[cid], rows, kg_groups) for cid, rows in load_run(rid).items() if cid in cases] for rid in args.run_ids}
        report = build_compare_report(compare_runs(by_run))
        (RUNS_DIR / f"compare-{'-vs-'.join(args.run_ids)}.md"[:200]).write_text(report, encoding="utf-8")
        print(report)
        return
    args.run_id = args.run_ids[0]
    runs = load_run(args.run_id)
    results = [score_case(cases[cid], rows, kg_groups) for cid, rows in runs.items() if cid in cases]
    summary = summarize(results, runs)
    out_dir = RUNS_DIR / args.run_id
    with open(out_dir / "results.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({**r, "violations": json.dumps(r.get("violations", {}), ensure_ascii=False)} for r in results)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    report = build_report(args.run_id, summary)
    (out_dir / "report.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
