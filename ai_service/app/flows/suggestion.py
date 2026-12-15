import json
import logging

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.clients import ConversationClient, KnowledgeClient
from app.common.llm import get_model
from app.common.tracing import build_run_config
from app.dto.diagnosis import CnnScore, DiagnosisInput
from app.dto.diagnosis_image import DiagnosisImage
from app.dto.suggestion import SuggestionInput, SuggestionReasons
from app.flows.chat import chat_graph
from app.flows.images import classify_diagnosis_images
from app.flows.prediction import build_prediction_input, normalize_extra_fields, rank_candidates
from app.prompt.suggestion_prompt import DEFAULT_ADVICE, SUGGESTION_DISCLAIMER, SUGGESTION_SYSTEM, URGENT_SIGNS

logger = logging.getLogger(__name__)

# ngưỡng "có dấu hiệu đủ hiếm" của bác sĩ là 2.0; ở mức đó lời mô tả thường của bệnh nhân hầu như không ra bệnh nào
PATIENT_MIN_SPECIFICITY = 1.0
# bệnh chỉ do ảnh đề xuất mà mô hình ít chắc thì không đưa cho bệnh nhân
MIN_IMAGE_CONFIDENCE = 0.2


def build_form(data: SuggestionInput) -> DiagnosisInput:
    lesion = {
        "id": "patient", "types": data.lesions, "colors": data.colors, "sites": data.sites,
        "surfaces": data.surfaces, "scale": "unknown", "shape": data.shapes, "borders": data.borders,
        "distribution": data.distribution, "length": "", "width": "", "diameter": "",
    }
    return DiagnosisInput.model_validate({
        "patient": {
            "age": "" if data.age is None else str(data.age), "ageUnit": "năm", "sex": data.sex,
            "occupation": data.occupation, "region": data.region, "states": data.states,
        },
        "lesions": [lesion],
        "extent": {"countRange": "", "count": "", "bsa": ""},
        "symptoms": {
            "items": {value: {"state": "yes", "severity": ""} for value in data.symptoms},
            "other": "", "duration": data.duration, "durationUnit": data.duration_unit, "course": data.course, "systemic": [],
        },
        "signs": [], "nerves": [], "motorSensory": [], "tests": [], "impression": "",
        "history": {
            "courseDescription": data.description, "diseases": [], "drugs": [], 
            "treatments": "\n".join(part for part in (data.treatments, data.background) if part), "response": data.response,
            "allergies": [], "exposures": data.exposures, "contact": data.contact, "contactWho": data.contact_who,
            "family": data.family,
        },
    })


async def run_suggestion(data: SuggestionInput, images: list[DiagnosisImage], knowledge: KnowledgeClient) -> dict:
    results = await classify_diagnosis_images(images) if images else []
    # nhiều ảnh: mỗi lớp lấy xác suất cao nhất, giống màn hình bác sĩ
    best: dict[str, dict] = {}
    for result in results:
        for item in result["scores"]:
            if item["disease"] not in best or item["confidence"] > best[item["disease"]]["confidence"]:
                best[item["disease"]] = item
    cnn_scores = [
        CnnScore(disease=item["disease"], confidence=item["confidence"], disease_ids=item["disease_ids"])
        for item in best.values()
    ]

    form = build_form(data)
    intake = build_prediction_input(form)
    intake.min_specificity = PATIENT_MIN_SPECIFICITY
    try:
        await normalize_extra_fields(form, intake, knowledge)
    except Exception as exc:
        logger.warning("Không chuẩn hoá được lời mô tả của bệnh nhân: %s", exc)
    _, entries, _, _ = await rank_candidates(intake, knowledge, cnn_scores)

    diseases: list[dict] = []
    for candidate, _, label in entries:
        name = candidate.name
        if not candidate.matches:
            # ứng viên chỉ từ ảnh mang nhãn tiếng Anh của mô hình
            name = best[label.disease]["name"] if label and label.confidence >= MIN_IMAGE_CONFIDENCE else ""
        if name:
            matched = list(dict.fromkeys(match.graph_name for match in candidate.matches if match.agrees))
            diseases.append({"disease_id": candidate.disease_id, "name": name, "matched": matched})
        if len(diseases) == 3:
            break

    reply = await explain_diseases(data.description, diseases) if diseases else None
    reasons = {item.disease_id: item.explanation for item in reply.diseases} if reply else {}
    warnings = [result["warning"] for result in results if result["warning"]]
    return {
        "diseases": [
            {"name": item["name"], "explanation": reasons.get(item["disease_id"]) or get_default_reason(item["matched"])}
            for item in diseases
        ],
        "advice": reply.advice[:5] if reply and reply.advice else DEFAULT_ADVICE,
        "warning": "Chưa đọc được một số ảnh bạn gửi." if warnings else None,
        "disclaimer": SUGGESTION_DISCLAIMER,
    }


def render_reply(result: dict) -> str:
    if result["diseases"]:
        lines = [f"{number}. **{item['name']}**: {item['explanation']}" for number, item in enumerate(result["diseases"], 1)]
        parts = ["**Bệnh bạn có thể đang gặp**", "\n".join(lines)]
    else:
        parts = ["Thông tin hiện có chưa đủ để gợi ý. Bạn có thể bổ sung thêm hoặc đặt lịch khám."]
    parts += ["**Lời khuyên**", "\n".join(f"- {line}" for line in result["advice"])]
    parts += ["**Đi khám ngay nếu**", "\n".join(f"- {line}" for line in URGENT_SIGNS)]
    parts += [result["warning"], f"_{result['disclaimer']}_"]
    return "\n\n".join(part for part in parts if part)


async def save_suggestion(data: SuggestionInput, user_id: str, result: dict, conversations: ConversationClient) -> dict:
    content = render_reply(result)
    exchange = await conversations.add_suggestion(data.conversation_id, {
        "user_id": user_id,
        "user_content": data.message,
        "attached_files": [{"storage_key": key} for key in data.file_keys],
        "ai_content": content,
    })
    # chatbot đọc lịch sử từ checkpoint riêng, không ghi vào đó thì câu hỏi tiếp theo không biết gợi ý vừa đưa
    try:
        await chat_graph.aupdate_state(
            build_run_config(data.conversation_id),
            {"messages": [
                HumanMessage(content=data.message, id=exchange["user_message"]["id"]),
                AIMessage(content=content, id=exchange["assistant_message"]["id"]),
            ]},
            as_node="qa",
        )
    except Exception as exc:
        logger.warning("Không ghi được gợi ý vào lịch sử chatbot: %s", exc)
    return exchange


def get_default_reason(matched: list[str]) -> str:
    return f"Khớp với: {', '.join(matched)}." if matched else "Gợi ý dựa trên ảnh bạn gửi."


async def explain_diseases(description: str, diseases: list[dict]) -> SuggestionReasons | None:
    content = json.dumps({"mo_ta": description, "benh": diseases}, ensure_ascii=False)
    try:
        model = get_model().with_structured_output(SuggestionReasons, method="function_calling")
        reply = await model.ainvoke([SystemMessage(content=SUGGESTION_SYSTEM), HumanMessage(content=content)])
        if not isinstance(reply, SuggestionReasons):
            raise ValueError("Model không trả SuggestionReasons")
    except Exception as exc:
        logger.warning("Không viết được lời giải thích cho bệnh nhân: %s", exc)
        return None
    return reply
