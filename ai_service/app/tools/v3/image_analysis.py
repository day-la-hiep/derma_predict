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
from app.tools.skin_image.vision import encode_image_data_uri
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
    best_prob_by_label: dict[str, float] = {}
    for result in results:
        if not result:
            continue
        for prediction in result.get("top", []):
            label = prediction["disease"]
            best_prob_by_label[label] = max(best_prob_by_label.get(label, 0.0), float(prediction["confidence"]))

    concept_table = get_concept_table()
    scores: list[dict[str, Any]] = []
    for label, prob in sorted(best_prob_by_label.items(), key=lambda pair: pair[1], reverse=True):
        concept_id = concept_table.find_by_cnn(label)
        disease_id = f"{PREFIX}{concept_id}" if concept_id else None
        scores.append({"label": label, "prob": round(prob, 4), "disease_id": disease_id})
    return scores


CNN_TOP_K = 3


async def classify_images(keys: list[str], *, per_image: bool = False, model_id: str | None = None) -> list[dict[str, Any]]:
    # model_id: model CNN người dùng chọn cho hội thoại (`AgentContext.image_model`); rỗng = model mặc định
    results = await asyncio.gather(*(predict_skin_image_labels(key, model_id or None) for key in keys))
    if not per_image:
        return merge_cnn_predictions(list(results))

    scores: list[dict[str, Any]] = []
    for image_index, result in enumerate(results, 1):
        # Giữ thứ tự gốc của từng ảnh (kể cả lớp chưa ánh xạ): nhãn rank 1 là nhãn đứng đầu, không thay bằng nhãn thấp hơn.
        top_scores = merge_cnn_predictions([result])[:CNN_TOP_K]
        for rank, score in enumerate(top_scores, 1):
            scores.append({**score, "image_index": image_index, "rank": rank})
    return scores


def parse_image_slots(text: str) -> tuple[list[Slot], str]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"không thấy JSON trong đầu ra: {text[:120]}")
    description = json.loads(text[start : end + 1])
    parsed_slots = Slots.model_validate({"items": description.get("items") or []}).items

    observed_slots: list[Slot] = []
    for slot in parsed_slots:
        if slot.slot not in _IMAGE_SLOTS or slot.assertion not in ("present", "absent"):
            continue
        if slot.text.strip().casefold() in _UNOBSERVED:
            continue
        observed_slots.append(slot)
    return observed_slots, str(description.get("quality") or "ok")


async def describe_image(key: str, index: int) -> tuple[list[Slot], str | None]:
    """Slot nhìn thấy trong ảnh (source=image, ref=index) và lý do bỏ ảnh nếu có."""
    image_bytes = await get_attachment_store().get_object_bytes(key)
    if image_bytes is None:
        return [], "không tải được ảnh"
    # shortcut: tạm bỏ lọc chất lượng ảnh bằng code (ngưỡng chưa đo trên ảnh thật); chỉ dựa vào model ảnh tự báo "quality: poor".
    if not settings.AGENT_VISION_MODEL:
        return [], None

    data_uri = await asyncio.to_thread(encode_image_data_uri, image_bytes)
    prompt = DESCRIBE_IMAGE_PRESENTATIONS
    graph_values = render_graph_values(await get_graph_vocabulary(), ("morphology", "color", "configuration", "location", "distribution"))
    if graph_values:
        prompt += GRAPH_VALUES_IMAGE.replace("{values}", graph_values)
    image_message = HumanMessage(content=[
        {"type": "image_url", "image_url": {"url": data_uri}},
        {"type": "text", "text": "Mô tả tổn thương trong ảnh."},
    ])
    messages = [SystemMessage(prompt), image_message]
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
    image_slots = [slot.model_copy(update={"source": "image", "ref": index}) for slot in slots]
    return image_slots, None


async def vlm_verify(key: str, phenotype: str) -> str:
    """Câu hỏi đóng trên ảnh: yes / no / unclear (unclear cả khi không có model ảnh, ảnh hỏng hay trả lời lạ)."""
    if not settings.AGENT_VISION_MODEL:
        return "unclear"
    image_bytes = await get_attachment_store().get_object_bytes(key)
    if image_bytes is None:
        return "unclear"
    data_uri = await asyncio.to_thread(encode_image_data_uri, image_bytes)
    image_message = HumanMessage(content=[
        {"type": "image_url", "image_url": {"url": data_uri}},
        {"type": "text", "text": f"Ảnh có dấu hiệu: {phenotype}?"},
    ])
    messages = [SystemMessage(VLM_VERIFY), image_message]
    reply = await asyncio.wait_for(get_model(settings.AGENT_VISION_MODEL).ainvoke(messages), timeout=settings.AGENT_VISION_TIMEOUT)

    answer = reply.text.strip()
    if not answer:
        return "unclear"
    first_word = answer.lower().split()[0].strip(".,!\"'")
    if first_word in ("yes", "no"):
        return first_word
    return "unclear"
