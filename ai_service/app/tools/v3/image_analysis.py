import asyncio
import json
import logging
from typing import Any, Literal

from derma_shared.disease_concepts import PREFIX, get_concept_table

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from app.common.llm import get_model
from app.config.settings import settings
from app.deps import get_attachment_store
from app.prompt.v3.pre_diagnosis_prompts import DESCRIBE_IMAGE_PRESENTATIONS, GRAPH_VALUES_IMAGE, VLM_VERIFY
from app.tools.skin_image.analysis import predict_skin_image_labels
from app.tools.skin_image.vision import _to_data_uri  # pyright: ignore[reportPrivateUsage]
from app.tools.v3.extract_slots import Slot, Slots
from app.tools.v3.graph_vocabulary import get_graph_vocabulary, render_graph_values

logger = logging.getLogger(__name__)

_IMAGE_SLOTS = ("morphology", "color", "configuration", "scale", "location", "distribution")
_UNOBSERVED = {"", "null", "unknown", "không rõ", "không xác định"}


class ImageObservation(BaseModel):
    slot: Literal["morphology", "color", "configuration", "scale", "location", "distribution"]
    text: str
    text_en: str
    assertion: Literal["present", "absent"]
    presentation_key: int | None


class ImageDescription(BaseModel):
    quality: Literal["ok", "poor"]
    items: list[ImageObservation]



def merge_cnn_predictions(results: list[dict[str, Any] | None]) -> list[dict[str, Any]]:
    """Nhiều ảnh: mỗi nhãn lấy xác suất cao nhất; gắn concept của bảng bệnh chuẩn (None nếu lớp không ứng với bệnh, vd Unknown_Normal)."""
    best: dict[str, float] = {}
    for result in results:
        for item in (result or {}).get("top", []):
            best[item["disease"]] = max(best.get(item["disease"], 0.0), float(item["confidence"]))
    table = get_concept_table()
    return [
        {"label": label, "prob": round(prob, 4), "disease_id": f"{PREFIX}{cid}" if (cid := table.find_by_cnn(label)) else None}
        for label, prob in sorted(best.items(), key=lambda x: x[1], reverse=True)
    ]


CNN_TOP_K = 3


async def classify_images(keys: list[str], *, per_image: bool = False, model_id: str | None = None) -> list[dict[str, Any]]:
    # model_id: model CNN người dùng chọn cho hội thoại (`AgentContext.image_model`); rỗng = model mặc định
    results = await asyncio.gather(*(predict_skin_image_labels(k, model_id or None) for k in keys))
    if not per_image:
        return merge_cnn_predictions(list(results))

    scores = []
    for index, result in enumerate(results, 1):
        # Giữ thứ tự gốc của từng ảnh (kể cả lớp chưa ánh xạ): nhãn rank 1 là nhãn đứng đầu, không thay bằng nhãn thấp hơn.
        top = merge_cnn_predictions([result])[:CNN_TOP_K]
        scores.extend({**score, "image_index": index, "rank": rank} for rank, score in enumerate(top, 1))
    return scores


def parse_image_slots(text: str) -> tuple[list[Slot], str]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"không thấy JSON trong đầu ra: {text[:120]}")
    raw = json.loads(text[start : end + 1])
    items = Slots.model_validate({"items": raw.get("items") or []}).items
    slots = [s for s in items if s.slot in _IMAGE_SLOTS and s.assertion in ("present", "absent")
             and s.text.strip().casefold() not in _UNOBSERVED]
    return slots, str(raw.get("quality") or "ok")


async def describe_image(key: str, index: int) -> tuple[list[Slot], str | None]:
    """Slot nhìn thấy trong ảnh (source=image, ref=index) và lý do bỏ ảnh nếu có."""
    data = await get_attachment_store().get_object_bytes(key)
    if data is None:
        return [], "không tải được ảnh"
    # shortcut: tạm bỏ lọc chất lượng ảnh bằng code (ngưỡng chưa đo trên ảnh thật); chỉ dựa vào model ảnh tự báo "quality: poor".
    if not settings.AGENT_VISION_MODEL:
        return [], None
    uri = await asyncio.to_thread(_to_data_uri, data)
    prompt = DESCRIBE_IMAGE_PRESENTATIONS
    if values := render_graph_values(await get_graph_vocabulary(), ("morphology", "color", "configuration", "location", "distribution")):
        prompt += GRAPH_VALUES_IMAGE.replace("{values}", values)
    messages = [SystemMessage(prompt), HumanMessage(content=[{"type": "image_url", "image_url": {"url": uri}}, {"type": "text", "text": "Mô tả tổn thương trong ảnh."}])]
    vision = get_model(settings.AGENT_VISION_MODEL)
    if settings.AGENT_VISION_MODEL.startswith("local:"):
        # Ràng buộc số nhóm để model local không điền tên slot vào trường này.
        vision = vision.bind(response_format={
            "type": "json_schema",
            "json_schema": {"name": "image_description", "schema": ImageDescription.model_json_schema()},
        })
    reply = await asyncio.wait_for(vision.ainvoke(messages), timeout=settings.AGENT_VISION_TIMEOUT)
    try:
        slots, quality = parse_image_slots(reply.text)
    except (ValueError, ValidationError) as exc:
        logger.warning("mô tả ảnh %s không đúng JSON: %s", key, exc)
        return [], None
    if quality == "poor":
        return [], "model ảnh báo ảnh không nhận định được"
    return [s.model_copy(update={"source": "image", "ref": index}) for s in slots], None


async def vlm_verify(key: str, phenotype: str) -> str:
    """Câu hỏi đóng trên ảnh: yes / no / unclear (unclear cả khi không có model ảnh, ảnh hỏng hay trả lời lạ)."""
    if not settings.AGENT_VISION_MODEL:
        return "unclear"
    data = await get_attachment_store().get_object_bytes(key)
    if data is None:
        return "unclear"
    uri = await asyncio.to_thread(_to_data_uri, data)
    messages = [SystemMessage(VLM_VERIFY), HumanMessage(content=[{"type": "image_url", "image_url": {"url": uri}}, {"type": "text", "text": f"Ảnh có dấu hiệu: {phenotype}?"}])]
    reply = await asyncio.wait_for(get_model(settings.AGENT_VISION_MODEL).ainvoke(messages), timeout=settings.AGENT_VISION_TIMEOUT)
    word = reply.text.strip().lower().split()[0].strip(".,!\"'") if reply.text.strip() else ""
    return word if word in ("yes", "no") else "unclear"
