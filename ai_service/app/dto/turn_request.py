"""Body của `POST /internal/turns` (consultation -> agent): mở turn mới. Kết quả không nằm ở đây: agent tự gọi
consultation (`/internal/turns/{id}/result`), xem contracts/README.md."""
from typing import Literal

from pydantic import BaseModel


class TurnAttachment(BaseModel):
    """1 ảnh đính kèm turn; `storage_key` là key MinIO (bucket ảnh đính kèm), node `qa` tự tải bytes để phân loại."""

    file_name: str
    content_type: str
    storage_key: str


class TurnRequest(BaseModel):
    type: Literal["turn"]
    conversation_id: str
    message_id: str  # id assistant message của turn
    # id tin người dùng trong DB: gán cho HumanMessage để tin trong checkpoint trùng id với bảng `messages`
    user_message_id: str | None = None
    corr_id: str | None = None
    content: str | None = None  # bắt buộc khi type="turn"
    attached_files: list[TurnAttachment] | None = None
