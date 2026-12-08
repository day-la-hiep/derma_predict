import asyncio
import logging

from app.dto.diagnosis_image import DiagnosisImage

logger = logging.getLogger(__name__)


async def classify_diagnosis_images(images: list[DiagnosisImage]) -> list[dict]:
    # Nạp torch khi thật sự có ảnh, không làm chậm endpoint dự đoán chỉ có dữ kiện nhập tay.
    from app.tools.skin_image.classifier import get_predictor

    results = []
    for image in images:
        try:
            top = await asyncio.to_thread(lambda: get_predictor().predict(image.data, 5))
            results.append({"name": image.name, "top": top, "warning": None})
        except Exception as exc:
            logger.warning("CNN không phân loại được ảnh: %s", exc)
            results.append(
                {
                    "name": image.name,
                    "top": [],
                    "warning": "CNN chưa phân loại được ảnh này. Kiểm tra ảnh hoặc checkpoint của model.",
                }
            )
    return results
