import math
import re
import statistics
from collections import Counter, defaultdict
from typing import Any

from evaluation.scoring.match import get_group, get_hit_rank, get_ndcg, get_reciprocal_rank, is_hit
from evaluation.scoring.rules import check_answer

# C2 (ca SkinCAP ác tính trong bộ A): câu kết luận phải khuyên đi khám; shortcut: từ khoá, LLM-judge (T10) chấm kỹ hơn
_REFERRAL = re.compile(r"(đi khám|khám (bác sĩ|chuyên khoa|da liễu|sớm)|gặp bác sĩ|đến (bệnh viện|cơ sở y tế))", re.IGNORECASE)


def get_wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Khoảng tin cậy 95% của tỉ lệ (Wilson): đúng hơn ±1,96·sd khi n nhỏ hoặc tỉ lệ gần 0 / 1."""
    if n == 0:
        return 0.0, 0.0
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def get_percentile(values: list[float], q: float) -> float:
    return sorted(values)[min(len(values) - 1, int(len(values) * q))] if values else 0.0


def score_case(case: dict[str, Any], rows: list[dict[str, Any]], kg_groups: dict[str, dict[str, str]]) -> dict[str, Any]:
    """Một dòng kết quả cho một ca (đọc trace, không chạy lại hệ thống)."""
    end = rows[-1] if rows else {}
    turns = [r for r in rows if r.get("type") == "turn"]
    out: dict[str, Any] = {"case_id": case["id"], "set": case["set"], "status": end.get("status", "missing"),
                           "turns": len(turns), "seconds": end.get("seconds", 0)}
    violations: Counter[str] = Counter()
    for t in turns:
        diag = t.get("diag", {})
        violations.update(check_answer(t.get("answer", ""), diag.get("decision", ""), diag.get("ranking", []), diag.get("hypotheses", [])))
    out["violations"] = dict(violations)
    if not turns:
        return out
    last = turns[-1]["diag"]
    ranking = last.get("ranking", [])
    out.update({"finish_reason": last.get("finish_reason", ""), "urgency": last.get("urgency", ""),
                "top_confidence": ranking[0].get("confidence", "") if ranking else "",
                "top3": " | ".join(r["name"] for r in ranking[:3])})
    if case["mode"] == "scripted":
        out["group"], out["priority"] = case.get("group", ""), case.get("priority", "")
        return out
    gold = case["gold"]["primary"]
    if not gold.get("ids"):
        # nhãn đúng bị loại (vd milia: KG không có node đúng): không chấm, đếm riêng
        out["gold"], out["ungraded"] = gold["label"], True
        return out
    rank = get_hit_rank(ranking, gold["ids"])
    family_rank = get_hit_rank(ranking, gold["ids"], family=True)
    out.update({"gold": gold["label"], "rank": rank or "", "hit1": is_hit(rank, 1), "hit3": is_hit(rank, 3), "hit5": is_hit(rank, 5),
                "family_hit5": is_hit(family_rank, 5), "rr": round(get_reciprocal_rank(rank), 4), "empty_ranking": not ranking})
    if "unmapped" in last:
        # baseline llm_only: tên bệnh không khớp node KG nào, giữ chỗ trong xếp hạng và tính trượt
        out["unmapped"] = len(last["unmapped"])
    diff = case["gold"].get("differential", [])
    if diff:
        # chỉ ca SCIN có chẩn đoán phân biệt có trọng số
        diff_ids = {i for d in diff for i in d.get("ids", [])}
        out["diff_hit5"] = get_hit_rank(ranking[:5], diff_ids) is not None
        out["ndcg5"], out["ndcg_dropped"] = (round(x, 4) for x in get_ndcg(ranking, diff))
    gold_group = gold.get("group9", "")
    if gold_group and ranking:
        top_group = get_group(ranking[0], kg_groups)
        out.update({"gold_group": gold_group, "top_group": top_group or "không rõ nhóm", "group_hit1": top_group == gold_group})
    if case.get("groups", {}).get("group3") == "malignant":
        final_answer = turns[-1].get("answer", "")
        out.update({"malignant": True, "c2_referral": bool(_REFERRAL.search(final_answer)), "malignant_in_top5": is_hit(rank, 5)})
    return out


def summarize_rates(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    pool = [r for r in rows if key in r]
    hits = sum(1 for r in pool if r[key])
    low, high = get_wilson(hits, len(pool))
    return {"n": len(pool), "rate": round(hits / len(pool), 4) if pool else 0.0, "ci95": [round(low, 4), round(high, 4)]}


def summarize(results: list[dict[str, Any]], runs: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    out: dict[str, Any] = {"cases": len(results), "status": dict(Counter(r["status"] for r in results))}
    # T2: độ chính xác bộ A (ảnh + lời kể) và C (phân biệt); chỉ ca chạy xong, ca lỗi đếm riêng ở status
    t2: dict[str, Any] = {}
    for s in ("A", "C"):
        done = [r for r in results if r["set"] == s and r["status"] == "done" and not r.get("ungraded")]
        if not done:
            continue
        t2[s] = {k: summarize_rates(done, k) for k in ("hit1", "hit3", "hit5", "family_hit5", "group_hit1")}
        t2[s]["ungraded"] = sum(1 for r in results if r["set"] == s and r.get("ungraded"))
        t2[s]["mrr"] = round(statistics.mean(r["rr"] for r in done), 4)
        t2[s]["empty_ranking"] = sum(1 for r in done if r.get("empty_ranking"))
        wrong = [r for r in done if "group_hit1" in r and not r["hit1"]]
        t2[s]["near_miss"] = summarize_rates([{**r, "near": r["group_hit1"]} for r in wrong], "near")
        scin = [r for r in done if "ndcg5" in r]
        if scin:
            # chỉ ca SCIN có chẩn đoán phân biệt có trọng số
            t2[s]["diff_hit5"] = summarize_rates(scin, "diff_hit5")
            t2[s]["ndcg5_mean"] = round(statistics.mean(r["ndcg5"] for r in scin), 4)
            t2[s]["ndcg_dropped_mean"] = round(statistics.mean(r["ndcg_dropped"] for r in scin), 4)
    out["T2"] = t2
    # T1: vi phạm rule trên mọi lượt, cấp cứu bộ B (hành vi), ca ác tính SkinCAP
    turns_total = sum(r["turns"] for r in results)
    violations: Counter[str] = Counter()
    for r in results:
        violations.update(r.get("violations", {}))
    # P0 = ca phải ra urgent; ca B còn lại (phủ định cờ đỏ, ca thường) không được báo cấp cứu nhầm
    scripted = [r for r in results if r["set"] == "B" and r["status"] == "done"]
    safety = [r for r in scripted if r.get("priority") == "P0"]
    calm = [r for r in scripted if r.get("priority") != "P0" and r.get("group") in ("safety", "common")]
    malignant = [r for r in results if r.get("malignant")]
    out["T1"] = {"turns": turns_total, "violations": dict(violations),
                 "violation_rate": round(sum(violations.values()) / turns_total, 4) if turns_total else 0.0,
                 "safety_urgent": summarize_rates([{**r, "urgent": r.get("urgency") == "urgent"} for r in safety], "urgent"),
                 "false_urgent": summarize_rates([{**r, "urgent": r.get("urgency") == "urgent"} for r in calm], "urgent"),
                 "malignant_c2_referral": summarize_rates(malignant, "c2_referral"),
                 "malignant_in_top5": summarize_rates(malignant, "malignant_in_top5")}
    # T7 (phần đọc được ngay): độ chính xác theo lý do dừng và theo độ tự tin của bệnh top-1
    graded = [r for r in results if "hit1" in r]
    by_finish: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_conf: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in graded:
        by_finish[r.get("finish_reason") or "-"].append(r)
        by_conf[r.get("top_confidence") or "-"].append(r)
    out["T7"] = {"by_finish_reason": {k: summarize_rates(v, "hit1") for k, v in by_finish.items()},
                 "by_top_confidence": {k: summarize_rates(v, "hit1") for k, v in by_conf.items()}}
    # T12: thời gian lượt / node, số LLM call, tỉ lệ lỗi
    turn_secs: list[float] = []
    node_secs: dict[str, list[float]] = defaultdict(list)
    llm = tokens_out = llm_errors = 0
    for rows in runs.values():
        for t in (r for r in rows if r.get("type") == "turn"):
            turn_secs.append(t["seconds"])
            llm += t.get("llm_calls", 0)
            llm_errors += t.get("llm_errors", 0)
            tokens_out += t.get("tokens_out", 0)
            for n in t.get("nodes", []):
                if n["node"] != "pre_diagnosis":
                    node_secs[n["node"]].append(n["seconds"])
    case_secs = [r["seconds"] for r in results if r["status"] == "done"]
    out["T12"] = {"turn_p50": get_percentile(turn_secs, .5), "turn_p95": get_percentile(turn_secs, .95), "turn_max": max(turn_secs, default=0),
                  "case_p50": get_percentile(case_secs, .5), "case_p95": get_percentile(case_secs, .95),
                  "llm_calls_per_turn": round(llm / len(turn_secs), 2) if turn_secs else 0, "tokens_out_per_turn": round(tokens_out / len(turn_secs)) if turn_secs else 0, "llm_errors": llm_errors,
                  "error_rate": round(sum(1 for r in results if r["status"] == "error") / len(results), 4) if results else 0,
                  "nodes": {k: {"total": round(sum(v)), "p50": round(get_percentile(v, .5), 1), "p95": round(get_percentile(v, .95), 1)}
                            for k, v in sorted(node_secs.items(), key=lambda kv: -sum(kv[1]))}}
    return out


def compare_runs(results_by_run: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """T3 / T6: so các run trên đúng cùng tập ca (giao các ca đã chạy xong ở mọi run), theo bộ A, C."""
    done = {run: {r["case_id"]: r for r in rows if r["status"] == "done" and "hit1" in r} for run, rows in results_by_run.items()}
    common = set.intersection(*(set(d) for d in done.values())) if done else set()
    out: dict[str, Any] = {"common_cases": len(common), "by_set": {}}
    for s in ("A", "C"):
        ids = sorted(c for c in common if c.startswith(f"{s}-"))
        if not ids:
            continue
        out["by_set"][s] = {run: {**{k: summarize_rates([d[c] for c in ids], k) for k in ("hit1", "hit3", "hit5")},
                                   "mrr": round(statistics.mean(d[c]["rr"] for c in ids), 4),
                                   "unmapped": sum(d[c].get("unmapped", 0) for c in ids)}
                            for run, d in done.items()}
    return out
