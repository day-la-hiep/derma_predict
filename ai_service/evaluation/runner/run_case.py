import asyncio
import json
import logging
import time
import traceback
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage

from app.context.agent_context import AgentContext
from evaluation.runner.local_store import EVAL_KEY_PREFIX
from evaluation.runner.recorder import RunRecorder

logger = logging.getLogger(__name__)

# một lượt graph đo thật ~40–90 s; quá 10 phút coi như treo
TURN_TIMEOUT = 600
# phần state chẩn đoán ghi vào trace sau mỗi lượt (đủ cho T1, T2, T7, T9, T12)
DIAG_FIELDS = ("facts", "hypotheses", "hypothesis_scores", "proposed", "evidence_links", "reflection", "decision", "question",
               "ranking", "urgency", "finish_reason", "red_flags", "rounds", "asked", "questions_asked", "claims", "retrieval_attempts")


def build_user_content(text: str, image_keys: list[str]) -> str:
    # cùng định dạng app/turn.py::_human_message_content để intake thấy ảnh như khi chạy thật
    if not image_keys:
        return text
    return text + "\n\n[Ảnh đính kèm]\n" + "\n".join(f'- name="{Path(k).name}" object_key="{k}"' for k in image_keys)


def get_last_answer(messages: list[Any]) -> str:
    return next((m.text for m in reversed(messages) if isinstance(m, AIMessage)), "")


async def run_turn(graph: Any, thread_id: str, text: str, image_keys: list[str], recorder: RunRecorder) -> tuple[dict[str, Any], AgentContext, float]:
    ctx = AgentContext(user_id="eval", conversation_id=thread_id, image_keys=image_keys)
    config: Any = {"configurable": {"thread_id": thread_id}, "callbacks": [recorder]}
    recorder.reset()
    started = time.perf_counter()
    await asyncio.wait_for(
        graph.ainvoke({"messages": [HumanMessage(content=build_user_content(text, image_keys))]}, config=config, context=ctx),
        timeout=TURN_TIMEOUT,
    )
    state = (await graph.aget_state(config)).values
    return state, ctx, time.perf_counter() - started


def build_turn_record(turn: int, user: str, state: dict[str, Any], ctx: AgentContext, seconds: float, recorder: RunRecorder) -> dict[str, Any]:
    diag = state.get("diag", {})
    return {
        "type": "turn", "turn": turn, "user": user, "answer": get_last_answer(state.get("messages", [])),
        "route": state.get("route", ""), "seconds": round(seconds, 2), **recorder.snapshot(),
        "diag": {k: diag[k] for k in DIAG_FIELDS if k in diag},
        # turn_hypotheses chỉ nằm trên context (gửi tab bác sĩ), không ở state
        "turn_hypotheses": ctx.turn_hypotheses,
    }


async def run_single(case: dict[str, Any], graph: Any, thread_id: str, write: Any, images: bool = True) -> str:
    # bộ A, C: 1 tin nhắn đủ hồ sơ (sinh ở bước 4), chấm ranking sau lượt này dù hệ thống chọn hỏi hay kết luận
    recorder = RunRecorder()
    text = case["patient"]["message"]
    keys = [EVAL_KEY_PREFIX + p for p in case["images"]] if images else []
    state, ctx, seconds = await run_turn(graph, thread_id, text, keys, recorder)
    write(build_turn_record(1, text, state, ctx, seconds, recorder))
    return "done"


async def run_baseline_case(case: dict[str, Any], config: str, write: Any, images: bool = True) -> str:
    # T3: không qua graph; ghi cùng dạng trace (diag.ranking) để score.py chấm như run thường
    from evaluation.runner.configs import run_baseline

    text = case["patient"]["message"]
    keys = [EVAL_KEY_PREFIX + p for p in case["images"]] if images else []
    started = time.perf_counter()
    diag = await asyncio.wait_for(run_baseline(config, text, keys), timeout=TURN_TIMEOUT)
    write({"type": "turn", "turn": 1, "user": text, "answer": ", ".join(r["name"] for r in diag["ranking"]), "route": config,
           "seconds": round(time.perf_counter() - started, 2), "nodes": [], "llm_calls": int(config == "llm_only"), "llm_errors": 0,
           "tokens_in": 0, "tokens_out": 0, "diag": diag, "turn_hypotheses": []})
    return "done"


async def run_scripted(case: dict[str, Any], graph: Any, thread_id: str, write: Any) -> str:
    recorder = RunRecorder()
    for turn, item in enumerate(case["patient"]["turns"], 1):
        state, ctx, seconds = await run_turn(graph, thread_id, item["user"], [], recorder)
        write({**build_turn_record(turn, item["user"], state, ctx, seconds, recorder), "expect": item.get("expect", [])})
    return "done"


async def run_case(case: dict[str, Any], graphs: dict[str, Any], run_id: str, out_dir: Path, images: bool = True, config: str = "full") -> str:
    out = out_dir / f"{case['id']}.jsonl"
    rows: list[dict[str, Any]] = []
    started = time.perf_counter()
    thread_id = f"{run_id}:{case['id']}"
    try:
        if config in ("llm_only", "cnn_only"):
            status = await run_baseline_case(case, config, rows.append, images)
        elif case["mode"] == "scripted":
            status = await run_scripted(case, graphs["with_triage"], thread_id, rows.append)
        else:
            status = await run_single(case, graphs["no_triage"], thread_id, rows.append, images)
        error = ""
    except Exception as exc:
        # một ca lỗi không dừng cả lượt chạy; ghi lại để resume chạy lại
        # %r: TimeoutError không có message, %s sẽ ra dòng log trống
        logger.warning("%s lỗi sau %d lượt: %r", case["id"], sum(1 for r in rows if r.get("type") == "turn"), exc)
        status, error = "error", traceback.format_exc(limit=8)
    rows.append({"type": "end", "case_id": case["id"], "set": case["set"], "status": status, "error": error,
                 "turns": sum(1 for r in rows if r.get("type") == "turn"), "seconds": round(time.perf_counter() - started, 2)})
    out.write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows), encoding="utf-8")
    return status
