from datetime import datetime
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

from app.context.agent_context import AgentContext
from app.prompt.v3.pre_diagnosis_prompts import EXTRACT_PRESENTATIONS, EXTRACT_SLOTS, GRAPH_VALUES_TEXT
from app.reasoning.structured_llm_calls import invoke_structured_with_retry
from app.state.v3.facts import Onset
from app.tools.v3.graph_vocabulary import get_graph_vocabulary, render_graph_values

# Ngoài 7 slot của doc, thêm drug / disease vì khối 4 (red flag) cần thuốc mới và khối 1 cần bệnh tiền sử từ lời kể.
SlotName = Literal["symptom", "morphology", "color", "configuration", "scale", "location", "distribution", "duration", "drug", "disease"]


class Slot(BaseModel):
    slot: SlotName
    text: str = Field(max_length=120)
    text_en: str = Field(default="", max_length=120)
    assertion: Literal["present", "absent", "family", "history"] = "present"
    # Code gán sau khi trích (lời kể / ảnh), không để LLM điền nên ẩn khỏi schema gửi model
    source: SkipJsonSchema[Literal["text", "image"]] = "text"
    answers_question: bool = False
    presentation_key: int | None = Field(default=None, ge=1, description="Nhóm biểu hiện trong tin [#i]")
    existing_group: int | None = Field(default=None, ge=1, description="Số [N#] của tổn thương đã biết mà dữ kiện nói tới")
    evolves_from: int | None = Field(default=None, ge=1, description="Số [N#] của tổn thương đã biết mà tổn thương mới này là chính nó đã đổi hình thái")
    onset: Onset | None = Field(default=None, description="Lúc chính chi tiết này bắt đầu nếu người bệnh nói (\"rát từ sáng\", \"nổi 3 ngày nay\")")
    ref: int = Field(default=1, description="Số [#i] của tin làm căn cứ")


class Slots(BaseModel):
    """Bản ghi nội bộ: dữ kiện lâm sàng mới trích từ lượt này."""

    items: list[Slot] = Field(default_factory=lambda: list[Slot]())


async def extract_slots(ctx: AgentContext, messages: list[str], known: list[str], question: str = "") -> list[Slot]:
    if not messages:
        return []
    # câu vừa hỏi: không có thì trả lời ngắn ("không có") không biết phủ định dấu hiệu nào
    asked = [f"Câu hệ thống vừa hỏi người bệnh: {question}", ""] if question else []
    # mốc để hiểu "hôm qua", "lại bị" và ngày cập nhật của tổn thương trong hồ sơ
    today = f"Hôm nay: {datetime.now().astimezone():%d/%m/%Y}"
    body = "\n".join([today, *asked, "Dữ kiện đã biết:\n" + ("\n".join(f"- {k}" for k in known) or "(chưa có)"), "", *(f"[#{i}] {m}" for i, m in enumerate(messages, 1))])
    prompt = EXTRACT_SLOTS + EXTRACT_PRESENTATIONS
    if values := render_graph_values(await get_graph_vocabulary()):
        prompt += GRAPH_VALUES_TEXT.replace("{values}", values)
    result = await invoke_structured_with_retry(ctx, Slots, [SystemMessage(content=prompt), HumanMessage(content=body)])
    # ref ngoài phạm vi = model bịa số; giữ dữ kiện nhưng không gắn nguồn sai
    return [
        s.model_copy(update={"source": "text", "ref": s.ref if 1 <= s.ref <= len(messages) else 0})
        for s in result.items if s.text.strip()
    ]
