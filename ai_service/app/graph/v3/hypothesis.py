import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from derma_shared.disease_concepts import PREFIX, get_concept_table
from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.middleware.tool_step_events import emit_tool_step
from app.state.v3.diagnosis import Hypothesis
from app.state.v3.facts import Fact, get_fact_weight
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from app.tools.v3.fuse_scores import fuse_scores
from app.tools.v3.guideline_search import search_by_symptom
from app.tools.v3.kg_rank_diseases import kg_rank_diseases
from app.tools.v3.propose_more import propose_more

logger = logging.getLogger(__name__)

CNN_GROUP_CHILDREN = 4
CNN_GROUP_WEIGHT = 0.5


async def _safe(name: str, coro: Any) -> list[dict[str, Any]]:
    # Một nguồn giả thuyết lỗi thì các nguồn còn lại vẫn xếp hạng được.
    try:
        return await coro
    except Exception as exc:  # noqa: BLE001
        logger.warning("hypothesize: nguồn %s lỗi: %s", name, exc)
        return []


async def _empty() -> list[dict[str, Any]]:
    return []


def get_history_signals(history: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Chẩn đoán cũ chỉ tăng ưu tiên, giảm theo thời gian như fact lịch sử."""
    out: list[dict[str, Any]] = []
    for item in history:
        if not item.get("disease_id"):
            continue
        moment = datetime.fromisoformat(item["time"]) if item.get("time") else now
        weight = get_fact_weight(Fact(slot="disease", text=item.get("name", ""), source="history", time=moment), now)
        out.append({"disease_id": item["disease_id"], "name": item.get("name") or item["disease_id"], "score": weight})
    return out


def get_cnn_signals(cnn: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Lớp CNN → điểm bệnh; lớp thô ứng với nhóm (Lichen, Tinea…) chia điểm cho vài bệnh con vì nhóm không phải chẩn đoán."""
    # nhãn chưa map sang node bệnh thì không vào xếp hạng, vẫn hiện ở bước intake
    table = get_concept_table()
    out: list[dict[str, Any]] = []
    for c in cnn:
        if not c.get("disease_id"):
            continue
        if not table.is_group(c["disease_id"]):
            out.append({"disease_id": c["disease_id"], "name": c["label"], "score": c["prob"]})
            continue
        # shortcut: con lấy theo thứ tự trong bảng (bệnh hay gặp xếp trước), trọng số 0.5 chọn tay, chưa đo; đo lại khi chạy run mới
        children = [cid for cid in table.get_children(c["disease_id"]) if not table.is_group(cid)][:CNN_GROUP_CHILDREN]
        out += [{"disease_id": f"{PREFIX}{cid}", "name": table.concepts[cid].name_en, "score": c["prob"] * CNN_GROUP_WEIGHT} for cid in children]
    return out


def render_hypotheses(hyps: list[Hypothesis]) -> str:
    return "\n".join(
        f"{i}. {h.name} ({h.disease_id}) {h.score:.2f} — " + ", ".join(f"{k} {v:.2f}" for k, v in h.signals.items())
        for i, h in enumerate(hyps, 1)
    ) or "(chưa có giả thuyết: chưa có dữ kiện khớp đồ thị, chưa có ảnh)"


async def hypothesize(state: PreDiagnosisState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    now = datetime.now(timezone.utc)
    facts = [Fact.model_validate(x) for x in state.get("facts", [])]
    # propose_more chỉ gọi ở lượt đầu có dữ kiện; kết quả lưu lại để lượt sau bệnh đề xuất (kể cả bệnh revise thêm) không rơi khỏi danh sách.
    # Đề xuất độc lập với KG / RAG nên chạy song song.
    need_propose = "proposed" not in state and bool(facts)
    kg, rag, fresh = await asyncio.gather(_safe("kg", kg_rank_diseases(facts)), _safe("rag", search_by_symptom(facts)),
                                          _safe("propose_more", propose_more(ctx, facts)) if need_propose else _empty())
    proposed = list(state.get("proposed", [])) if not need_propose else fresh
    signals = {"kg": kg, "cnn": get_cnn_signals(state.get("cnn_scores", [])), "history": get_history_signals(state.get("history_diseases", []), now), "rag": rag}
    # bệnh reflect đã loại (revise) không quay lại ở lượt sau
    dropped = set(state.get("dropped", []))
    hyps = [h for h in fuse_scores(signals, proposed) if h.disease_id not in dropped]
    await emit_tool_step(ctx, "hypothesize", {"sources": {k: len(v) for k, v in signals.items()}, "proposed": len(proposed)}, render_hypotheses(hyps))
    out: dict[str, Any] = {"hypotheses": [h.model_dump() for h in hyps], "hypothesis_scores": {h.disease_id: h.score for h in hyps}}
    if facts:
        out["proposed"] = proposed
    return out
