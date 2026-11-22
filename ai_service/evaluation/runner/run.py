import argparse
import asyncio
import hashlib
import json
import logging
import subprocess
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from evaluation.dataset.paths import AI_ROOT, REPO_ROOT, STEP5_TESTSET, read_jsonl
from evaluation.runner.configs import BASELINES, CONFIGS, apply_ablation
from evaluation.runner.local_store import install_local_store

logger = logging.getLogger(__name__)

RUNS_DIR = AI_ROOT / "data" / "evaluation" / "v3" / "runs"


def is_done(path: Path) -> bool:
    if not path.exists():
        return False
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    # ca lỗi chạy lại khi resume; ca done thì giữ
    return bool(lines) and json.loads(lines[-1]).get("status") == "done"


def parse_limit(raw: str) -> dict[str, int]:
    """"10" = 10 ca mỗi bộ; "A=60,C=20" = riêng từng bộ (tập con ablation T6); "" hoặc "0" = tất cả."""
    if "=" not in raw:
        return {"*": int(raw or 0)}
    return {k.strip(): int(v) for k, v in (item.split("=") for item in raw.split(",") if item.strip())}


def pick_cases(cases: list[dict[str, Any]], sets: list[str], limit: int | dict[str, int], ids: list[str]) -> list[dict[str, Any]]:
    if ids:
        return [c for c in cases if c["id"] in ids]
    limits = limit if isinstance(limit, dict) else {"*": limit}
    picked: list[dict[str, Any]] = []
    for s in sets:
        pool = [c for c in cases if c["set"] == s]
        n = limits.get(s, limits.get("*", 0))
        picked += interleave_by_disease(pool)[:n] if n else pool
    return picked


def interleave_by_disease(pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # testset xếp liền các ca cùng bệnh: không xoay vòng thì `--limit 5` ra 5 ca cùng một bệnh
    groups: dict[str, list[dict[str, Any]]] = {}
    for case in pool:
        groups.setdefault(case["gold"].get("primary", {}).get("label", case["id"]), []).append(case)
    out: list[dict[str, Any]] = []
    while any(groups.values()):
        for items in groups.values():
            if items:
                out.append(items.pop(0))
    return out


def check_vision() -> bool:
    from app.config.settings import settings

    if not settings.AGENT_VISION_MODEL.startswith("local:"):
        return bool(settings.AGENT_VISION_MODEL)
    try:
        with urllib.request.urlopen(settings.LOCAL_LLM_BASE_URL.removesuffix("/v1") + "/api/tags", timeout=3):
            return True
    except OSError as exc:
        logger.warning("model mô tả ảnh local không chạy (%s): bộ B chỉ dùng CNN", exc)
        return False


def build_run_meta(args: argparse.Namespace, n_cases: int, vision: bool) -> dict[str, Any]:
    from app.config.settings import settings
    from app.graph.v3.reflect import MAX_QUESTION_ROUNDS
    from app.tools.v3.fuse_scores import WEIGHTS

    def git(*cmd: str) -> str:
        return subprocess.run(["git", *cmd], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()

    return {
        "run_id": args.run_id, "started_at": datetime.now().isoformat(timespec="seconds"), "args": vars(args), "cases": n_cases,
        "commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain", "--", "ai_service/app")),
        "agent_model": settings.AGENT_MODEL, "openrouter_providers": settings.OPENROUTER_PROVIDERS,
        "vision_model": settings.AGENT_VISION_MODEL if vision else "", "weights": WEIGHTS, "max_question_rounds": MAX_QUESTION_ROUNDS,
        "testset_sha256": hashlib.sha256(STEP5_TESTSET.read_bytes()).hexdigest(),
    }


def build_graphs(vision: bool) -> dict[str, Any]:
    from langgraph.checkpoint.memory import InMemorySaver

    from app.config.settings import settings
    from app.graph.chat_graph import build_chat_graph

    if not vision:
        # tránh mỗi ảnh chờ timeout kết nối tới model local đang tắt
        settings.AGENT_VISION_MODEL = ""
    graphs: dict[str, Any] = {}
    triage_enabled = settings.AGENT_TRIAGE_ENABLED
    # A, B, D là ca bệnh: bỏ bước lọc intent để đo đúng luồng tiền chẩn đoán; C giữ triage như khi chạy thật
    for name, triage in (("no_triage", False), ("with_triage", triage_enabled)):
        settings.AGENT_TRIAGE_ENABLED = triage
        graphs[name] = build_chat_graph(InMemorySaver(), version="v3")
    settings.AGENT_TRIAGE_ENABLED = triage_enabled
    return graphs


async def run_all(args: argparse.Namespace) -> None:
    from evaluation.runner.run_case import run_case

    out_dir = RUNS_DIR / args.run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = pick_cases(read_jsonl(STEP5_TESTSET), args.set.split(","), parse_limit(args.limit), args.ids.split(",") if args.ids else [])
    if args.config in BASELINES:
        # baseline chỉ có nghĩa với ca có bệnh đúng; cnn_only cần ảnh (bộ A)
        cases = [c for c in cases if c["mode"] == "single" and (args.config != "cnn_only" or c["images"])]
    elif args.config != "full":
        apply_ablation(args.config)
    todo = [c for c in cases if not is_done(out_dir / f"{c['id']}.jsonl")]
    vision = check_vision()
    install_local_store()
    graphs = build_graphs(vision)
    meta_path = out_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta.setdefault("resumes", []).append(build_run_meta(args, len(cases), vision))
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("run %s: %d ca, %d đã xong, chạy %d", args.run_id, len(cases), len(cases) - len(todo), len(todo))

    sem = asyncio.Semaphore(args.concurrency)
    statuses: Counter[str] = Counter()

    async def run_one(case: dict[str, Any]) -> None:
        async with sem:
            status = await run_case(case, graphs, args.run_id, out_dir, not args.no_images, args.config)
            statuses[status] += 1
            logger.info("[%d/%d] %s → %s", sum(statuses.values()), len(todo), case["id"], status)

    await asyncio.gather(*(run_one(c) for c in todo))
    logger.info("run %s xong: %s", args.run_id, dict(statuses))


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy bộ test tiền chẩn đoán v3 qua chat graph (không qua RabbitMQ / FE)")
    parser.add_argument("--run-id", default=datetime.now().strftime("%Y%m%d-%H%M"))
    parser.add_argument("--set", default="A,B,C", help="các bộ, cách nhau bởi dấu phẩy")
    parser.add_argument("--limit", default="0", help='số ca mỗi bộ ("10") hoặc riêng từng bộ ("A=60,C=20"); 0 = tất cả')
    parser.add_argument("--config", choices=CONFIGS, default="full", help="full | ablation T6 (no_kg, no_rag, no_cnn) | baseline T3 (llm_only, cnn_only)")
    parser.add_argument("--ids", default="", help="chỉ chạy các id này (phẩy)")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--no-images", action="store_true", help="bộ A không gửi ảnh (đo phần đóng góp của ảnh, T6)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for noisy in ("httpx", "httpcore", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    asyncio.run(run_all(args))


if __name__ == "__main__":
    main()
