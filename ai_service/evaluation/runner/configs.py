import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Ablation (T6): tắt một nguồn bằng cách thay hàm ở module của node (node tra tên trong globals lúc chạy), không sửa code hệ thống.
# Baseline (T3): không chạy graph, xem run_baseline.
ABLATIONS = ("no_kg", "no_rag", "no_cnn")
BASELINES = ("llm_only", "cnn_only")
CONFIGS = ("full", *ABLATIONS, *BASELINES)
BASELINE_TOP = 5


async def _empty_list(*_: Any, **__: Any) -> list[Any]:
    return []


def apply_ablation(name: str) -> None:
    from app.graph.v3 import intake

    if name == "no_cnn":
        # điểm CNN rỗng ngay ở intake; mô tả ảnh (model vision) vẫn chạy
        intake.classify_images = _empty_list  # type: ignore[assignment]
    elif name in ("no_kg", "no_rag"):
        # shortcut: ablation tắt nguồn của luồng giả thuyết cũ; luồng gather mới chưa có điểm tắt tương ứng.
        raise ValueError(f"ablation {name} chưa hỗ trợ luồng gather → reflect")
    else:
        raise ValueError(f"không phải ablation: {name}")
    logger.info("ablation %s: đã tắt nguồn", name)


class BaselineDiagnoses(BaseModel):
    names: list[str] = Field(description="Tối đa 5 tên bệnh da tiếng Anh chuẩn (như trong sách giáo khoa), khả nghi nhất trước")


LLM_ONLY_PROMPT = """Bạn là bác sĩ da liễu. Đọc lời kể của người bệnh, liệt kê tối đa 5 chẩn đoán khả nghi nhất, khả nghi nhất trước.
Chỉ ghi tên bệnh tiếng Anh chuẩn (vd "psoriasis", "atopic dermatitis"), không giải thích."""


def get_ranking_from_names(names: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """Dùng cùng bảng bệnh với gold để chấm baseline; tên thiếu ID vẫn giữ vị trí trong xếp hạng."""
    import json

    from evaluation.dataset.paths import LABEL_OVERRIDES
    from evaluation.dataset.step2_map_labels import build_label_map, normalize_label

    if not names:
        return [], []
    label_map = build_label_map(names, json.loads(LABEL_OVERRIDES.read_text(encoding="utf-8")))
    ids = {n: label_map.get(normalize_label(n), {}).get("ids", []) for n in names}
    # nhiều id cho một tên → ghép "_" như id gộp của KG; chấm điểm tách lại thành tập id
    ranking = [{"disease_id": f"disease:{'_'.join(ids[n])}" if ids[n] else "", "name": n} for n in names]
    return ranking, [n for n in names if not ids[n]]


async def run_llm_only(message: str) -> dict[str, Any]:
    from app.common.llm import get_model

    model = get_model().with_structured_output(BaselineDiagnoses)
    result: Any = await model.ainvoke([SystemMessage(content=LLM_ONLY_PROMPT), HumanMessage(content=message)])
    names = [n.strip() for n in result.names if n.strip()][:BASELINE_TOP]
    ranking, unmapped = get_ranking_from_names(names)
    return {"ranking": ranking, "unmapped": unmapped, "decision": "answer"}


async def run_cnn_only(image_keys: list[str]) -> dict[str, Any]:
    from app.tools.v3.image_analysis import classify_images

    scores = await classify_images(image_keys) if image_keys else []
    top = sorted((s for s in scores if s.get("disease_id")), key=lambda s: -float(s.get("prob") or 0))[:BASELINE_TOP]
    ranking = [{"disease_id": s["disease_id"], "name": s.get("label", ""), "prob": s.get("prob")} for s in top]
    return {"ranking": ranking, "unmapped": [], "decision": "answer"}


async def run_baseline(name: str, message: str, image_keys: list[str]) -> dict[str, Any]:
    if name == "llm_only":
        return await run_llm_only(message)
    if name == "cnn_only":
        return await run_cnn_only(image_keys)
    raise ValueError(f"không phải baseline: {name}")

