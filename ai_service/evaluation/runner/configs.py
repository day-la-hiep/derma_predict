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


async def _empty_dict(*_: Any, **__: Any) -> dict[str, Any]:
    return {}


class _NoProfileClient:
    """Knowledge client cho retrieve: hồ sơ bệnh KG rỗng (bảng không còn bằng chứng KG), các lời gọi khác giữ nguyên."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return _empty_dict if name == "get_disease_profiles" else getattr(self._inner, name)


def apply_ablation(name: str) -> None:
    from app.graph.v3 import hypothesis, intake, retrieval

    if name == "no_kg":
        # bỏ cả tín hiệu xếp hạng KG lẫn bằng chứng KG trong bảng; giữ link fact → node ở intake (đó là chuẩn hoá dữ kiện, không phải nguồn)
        hypothesis.kg_rank_diseases = _empty_list  # type: ignore[assignment]
        get_client = retrieval.get_knowledge_client
        retrieval.get_knowledge_client = lambda: _NoProfileClient(get_client())  # type: ignore[assignment]
    elif name == "no_rag":
        # bỏ tín hiệu sách khi lấy giả thuyết và mọi đoạn sách làm bằng chứng (tổng quan, theo ô, retrieve_more)
        hypothesis.search_by_symptom = _empty_list  # type: ignore[assignment]
        retrieval.search_by_disease = _empty_list  # type: ignore[assignment]
        retrieval.search_by_fact = _empty_list  # type: ignore[assignment]
        retrieval.search_guideline = _empty_list  # type: ignore[assignment]
    elif name == "no_cnn":
        # điểm CNN rỗng ngay ở intake nên hypothesize lẫn reflect đều không thấy; mô tả ảnh (model vision) vẫn chạy
        intake.classify_images = _empty_list  # type: ignore[assignment]
    else:
        raise ValueError(f"không phải ablation: {name}")
    logger.info("ablation %s: đã tắt nguồn", name)


class BaselineDiagnoses(BaseModel):
    names: list[str] = Field(description="Tối đa 5 tên bệnh da tiếng Anh chuẩn (như trong sách giáo khoa), khả nghi nhất trước")


LLM_ONLY_PROMPT = """Bạn là bác sĩ da liễu. Đọc lời kể của người bệnh, liệt kê tối đa 5 chẩn đoán khả nghi nhất, khả nghi nhất trước.
Chỉ ghi tên bệnh tiếng Anh chuẩn (vd "psoriasis", "atopic dermatitis"), không giải thích."""


async def get_ranking_from_names(names: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """Tên bệnh → id KG theo đúng cách bước 2 map nhãn đúng (alias viết tay, biến thể đảo từ, chỉ nút da liễu), để baseline
    không bị chấm trượt oan vì cách map khác với gold; tên không khớp vẫn giữ chỗ trong xếp hạng (tính trượt)."""
    import json

    from evaluation.dataset.paths import LABEL_OVERRIDES
    from evaluation.dataset.step2_map_labels import build_label_map, normalize_label

    if not names:
        return [], []
    label_map = await build_label_map(names, json.loads(LABEL_OVERRIDES.read_text(encoding="utf-8")))
    ids = {n: label_map.get(normalize_label(n), {}).get("ids", []) for n in names}
    # nhiều id cho một tên → ghép "_" như id gộp của KG; chấm điểm tách lại thành tập id
    ranking = [{"disease_id": f"disease:{'_'.join(ids[n])}" if ids[n] else "", "name": n} for n in names]
    return ranking, [n for n in names if not ids[n]]


async def run_llm_only(message: str) -> dict[str, Any]:
    from app.common.llm import get_model

    model = get_model().with_structured_output(BaselineDiagnoses)
    result: Any = await model.ainvoke([SystemMessage(content=LLM_ONLY_PROMPT), HumanMessage(content=message)])
    names = [n.strip() for n in result.names if n.strip()][:BASELINE_TOP]
    ranking, unmapped = await get_ranking_from_names(names)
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

