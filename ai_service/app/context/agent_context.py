"""Context riêng cho từng lần chạy graph"""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentContext:
    user_id: str
    conversation_id: str
    # Hồ sơ bệnh nhân của hội thoại: khoá của memory dài hạn; rỗng (test, debug) thì không đọc / ghi memory.
    patient_profile_id: str = ""
    # FE cần để gắn event vào đúng tin nhắn đang stream; rỗng khi test không stream.
    message_id: str = ""
    # `classify_skin_image` đối chiếu với danh sách này vì LLM hay chép sai object_key.
    image_keys: list[str] = field(default_factory=list)
    # "provider:model" đã resolve từ `Conversation.model`; rỗng thì `select_model` fallback `settings.AGENT_MODEL`.
    model: str = ""
    # id model CNN dùng để phân loại ảnh đính kèm (key trong `settings.SKIN_CNN_MODELS`); rỗng = default.
    image_model: str = ""
    # Middleware append trực tiếp; worker giữ cùng reference nên đọc được sau `astream()` để Core lưu lại
    # (SSE không replay được khi load lại hội thoại).
    reasoning_steps: list[dict[str, Any]] = field(default_factory=list)
    # Kết quả lâm sàng của lượt, các node ghi vào đây; `turn.py` gửi về Core khi lượt xong (cùng cách `reasoning_steps`).
    turn_facts: list[dict[str, Any]] = field(default_factory=list)
    # Đã ghi `turn_facts` vào graph theo dõi (nguồn `patient_context` của gather ghi sớm để đọc được fact của chính lượt này); `turn.py` khỏi ghi lại.
    turn_facts_saved: bool = False
    # Fact của nhóm ảnh đang chờ xác nhận vị trí, dạng tổn thương mới; `turn.py` ghi nếu lượt này không hỏi xác nhận
    pending_link_facts: list[dict[str, Any]] = field(default_factory=list)
    pending_link_held: bool = False
    turn_hypotheses: list[dict[str, Any]] = field(default_factory=list)
    # CNN từng ảnh của lượt `{storage_key, top_k: [{label, score}]}`: clinical gắn vào đợt bệnh cho màn bác sĩ.
    turn_images: list[dict[str, Any]] = field(default_factory=list)
    # Số lần đã gọi theo tên hiển thị của tool trong lượt (vòng lặp tra cứu gọi lại cùng tool) → id bước không đè nhau.
    tool_counts: dict[str, int] = field(default_factory=dict)
