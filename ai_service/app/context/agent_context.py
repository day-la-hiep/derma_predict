"""Context của một lượt; chỉ gồm thông tin của hội thoại, không có gì về người dùng hay hồ sơ (chat không cá nhân hoá)."""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentContext:
    conversation_id: str
    # FE cần để gắn event vào đúng tin nhắn đang stream; rỗng khi test không stream.
    message_id: str = ""
    image_keys: list[str] = field(default_factory=list)
    # "provider:model" đã resolve từ `Conversation.model`; rỗng thì `get_model` dùng `settings.AGENT_MODEL`.
    model: str = ""
    # id model CNN dùng để phân loại ảnh đính kèm (key trong `settings.SKIN_CNN_MODELS`); rỗng = default.
    image_model: str = ""
    audience: str = ""
    # Node append trực tiếp; `turn.py` giữ cùng reference nên đọc được sau `astream()` để conversation lưu lại
    # (SSE không replay được khi load lại hội thoại).
    reasoning_steps: list[dict[str, Any]] = field(default_factory=list)
    # Số lần đã gọi theo tên hiển thị của bước trong lượt → id bước không đè nhau.
    tool_counts: dict[str, int] = field(default_factory=dict)
