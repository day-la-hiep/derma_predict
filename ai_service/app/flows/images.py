import asyncio
import logging

from derma_shared.disease_concepts import get_concept_table

from app.dto.diagnosis_image import DiagnosisImage

logger = logging.getLogger(__name__)


async def classify_diagnosis_images(images: list[DiagnosisImage], model_id: str | None = None) -> list[dict]:
    # Nạp torch khi thật sự có ảnh, không làm chậm endpoint dự đoán chỉ có dữ kiện nhập tay.
    from app.tools.skin_image.classifier import get_predictor

    table = get_concept_table()
    results = []
    for image in images:
        try:
            predictor = get_predictor(model_id)
            # giữ softmax mọi lớp để AI gộp điểm ảnh theo ln(p·K); màn hình chỉ hiện top 5
            scores = await asyncio.to_thread(lambda: predictor.predict(image.data, predictor.num_classes))
            for item in scores:
                item["disease_ids"] = get_cnn_disease_ids(item["disease"])
                concept = table.get(table.find_by_cnn(item["disease"]) or "")
                item["name"] = concept.name_vi if concept else ""
            results.append({"name": image.name, "top": scores[:5], "scores": scores, "warning": None})
        except Exception as exc:
            logger.warning("CNN không phân loại được ảnh: %s", exc)
            results.append(
                {
                    "name": image.name,
                    "top": [],
                    "scores": [],
                    "warning": "CNN chưa phân loại được ảnh này. Kiểm tra ảnh hoặc checkpoint của model.",
                }
            )
    return results


def get_cnn_disease_ids(cnn_class: str) -> list[str]:
    # nhãn CNN thường là nhóm bệnh: trả cả nhóm, bệnh cha và các bệnh con để FE ghép với ứng viên graph
    table = get_concept_table()
    concept_id = table.find_by_cnn(cnn_class)
    if concept_id is None:
        logger.warning("Nhãn CNN %s chưa có trong bảng bệnh chuẩn, không ghép được với graph", cnn_class)
        return []
    return sorted(f"disease:{cid}" for cid in table.get_family(concept_id))
