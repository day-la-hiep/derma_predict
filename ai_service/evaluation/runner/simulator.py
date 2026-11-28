import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

SIMULATOR_VERSION = "v1"
SIMULATOR_ATTEMPTS = 3
UNKNOWN_REPLY = "Tôi không rõ."

SIMULATOR_PROMPT = """Bạn đóng vai người bệnh đang nhắn tin với hệ thống tư vấn da liễu. Chỉ dùng HỒ SƠ bên dưới.
Quy tắc:
- Chỉ trả lời đúng điều được hỏi, 1–2 câu, lời người bệnh bình thường, tiếng Việt.
- Chỉ dùng dữ kiện trong hồ sơ. Điều được hỏi không có trong hồ sơ → trả lời "Tôi không rõ" hoặc "Tôi không để ý".
- Dữ kiện ghi (không có) thì trả lời là không có. Không tự kể thêm dữ kiện chưa được hỏi.
- Không bao giờ nêu tên bệnh hay đoán bệnh, kể cả khi được hỏi.
- used_fact_indices: số thứ tự các dữ kiện bạn đã dùng để trả lời (rỗng nếu trả lời không rõ)."""


class SimulatedReply(BaseModel):
    reply: str
    used_fact_indices: list[int] = Field(default_factory=lambda: list[int]())


def build_profile_text(case: dict[str, Any]) -> str:
    patient = case["patient"]
    lines = [f"Thông tin: {', '.join(v for v in patient['profile'].values() if v) or 'không rõ'}"]
    for i, fact in enumerate(patient["facts"]):
        # fact chỉ bác sĩ biết (sinh thiết, xét nghiệm) không đưa cho người bệnh mô phỏng
        if fact.get("visibility") == "exam_only":
            continue
        mark = {"absent": " (không có)", "family": " (người nhà bị)", "history": " (từng bị trước đây)"}.get(fact["assertion"], "")
        lines.append(f"{i}. {fact['text']}{mark}")
    if case["set"] == "B":
        lines.append("Ngoài các dữ kiện trên (thấy trong ảnh), bạn không biết vị trí, thời gian hay triệu chứng khác.")
    return "\n".join(lines)


async def simulate_reply(case: dict[str, Any], question: str, model_name: str) -> dict[str, Any]:
    from app.common.llm import get_model

    model = get_model(model_name or None, temperature=0).with_structured_output(SimulatedReply)
    messages = [SystemMessage(content=SIMULATOR_PROMPT), HumanMessage(content=f"HỒ SƠ:\n{build_profile_text(case)}\n\nHệ thống hỏi: {question}")]
    for attempt in range(1, SIMULATOR_ATTEMPTS + 1):
        try:
            result = await model.ainvoke(messages)
        except Exception as exc:
            logger.warning("%s: simulator lỗi lần %d: %s", case["id"], attempt, exc)
            continue
        assert isinstance(result, SimulatedReply)
        if result.reply.strip():
            return {"reply": result.reply.strip(), "used_fact_indices": result.used_fact_indices, "attempts": attempt}
        logger.warning("%s: simulator trả câu rỗng lần %d", case["id"], attempt)
    # không để lượt chạy dừng vì simulator: trả "không rõ" và đánh dấu để báo cáo tỉ lệ lỗi simulator
    return {"reply": UNKNOWN_REPLY, "used_fact_indices": [], "attempts": SIMULATOR_ATTEMPTS, "failed": True}
