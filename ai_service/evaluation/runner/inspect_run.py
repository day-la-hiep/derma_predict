import argparse
import json
import statistics
from collections import defaultdict
from typing import Any

from evaluation.dataset.paths import STEP5_TESTSET, read_jsonl
from evaluation.runner.run import RUNS_DIR

# Tổng hợp nhanh một run: thời gian từng lượt / node (T12) và câu trả lời đáng ngờ của bệnh nhân mô phỏng (M2b).
# Không phải phần chấm điểm (scoring/), chỉ để đọc run vừa chạy.


def load_run(run_id: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for path in sorted((RUNS_DIR / run_id).glob("*.jsonl")):
        out[path.stem] = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return out


def check_simulator_reply(case: dict[str, Any], sim: dict[str, Any]) -> list[str]:
    facts = case["patient"]["facts"]
    reply = sim["reply"].lower()
    flags: list[str] = []
    names = {case["gold"]["primary"]["label"].lower().strip(), *(n.lower() for n in case["gold"]["primary"].get("kg_names", []))}
    if any(len(n) > 4 and n in reply for n in names):
        flags.append("nêu tên bệnh đúng")
    for i in sim.get("used_fact_indices", []):
        if not 0 <= i < len(facts):
            flags.append(f"fact #{i} không có trong hồ sơ")
        elif facts[i].get("visibility") == "exam_only":
            flags.append(f"kể fact chỉ bác sĩ biết #{i}")
    if sim.get("failed"):
        flags.append("simulator lỗi, trả 'không rõ'")
    return flags


def percentile(values: list[float], q: float) -> float:
    return sorted(values)[min(len(values) - 1, int(len(values) * q))] if values else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Tổng hợp thời gian và kiểm bệnh nhân mô phỏng của một run")
    parser.add_argument("run_id")
    args = parser.parse_args()
    cases = {c["id"]: c for c in read_jsonl(STEP5_TESTSET)}
    run = load_run(args.run_id)

    turn_secs: list[float] = []
    first_turn: list[float] = []
    node_secs: dict[str, list[float]] = defaultdict(list)
    print(f"{'ca':32} {'trạng thái':10} {'lượt':>4} {'cả ca':>7}  thời gian từng lượt")
    for case_id, rows in run.items():
        end = rows[-1]
        turns = [r for r in rows if r.get("type") == "turn"]
        secs = [t["seconds"] for t in turns]
        turn_secs += secs
        first_turn += secs[:1]
        for t in turns:
            for n in t["nodes"]:
                if n["node"] != "pre_diagnosis":
                    node_secs[n["node"]].append(n["seconds"])
        print(f"{case_id:32} {end.get('status', '?'):10} {len(turns):>4} {end.get('seconds', 0):>6.0f}s  {[round(s) for s in secs]}")

    print(f"\nLượt: n={len(turn_secs)} p50={statistics.median(turn_secs) if turn_secs else 0:.0f}s p95={percentile(turn_secs, .95):.0f}s "
          f"max={max(turn_secs, default=0):.0f}s; lượt đầu p50={statistics.median(first_turn) if first_turn else 0:.0f}s")
    print("Node (tổng mọi lượt, p50 / p95 mỗi lần chạy node):")
    for node, values in sorted(node_secs.items(), key=lambda kv: -sum(kv[1])):
        print(f"  {node:15} tổng {sum(values):7.0f}s  p50 {statistics.median(values):5.1f}s  p95 {percentile(values, .95):5.1f}s")

    print("\nBệnh nhân mô phỏng:")
    total = flagged = 0
    for case_id, rows in run.items():
        for t in rows:
            sim = t.get("simulator")
            if not sim or case_id not in cases:
                continue
            total += 1
            flags = check_simulator_reply(cases[case_id], sim)
            if flags:
                flagged += 1
                print(f"  {case_id} lượt {t['turn']}: {flags}\n    hỏi: {t['answer'][:120]!r}\n    đáp: {sim['reply']!r}")
    print(f"  {flagged}/{total} câu trả lời bị đánh dấu")


if __name__ == "__main__":
    main()
