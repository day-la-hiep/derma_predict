class TurnRequest(BaseModel):
    type: Literal["turn"]
    conversation_id: str
    message_id: str  # id assistant message của turn
    # id tin người dùng trong DB (type="turn"): gán cho HumanMessage để nguồn của fact trỏ đúng bảng `messages`
    user_message_id: str | None = None
    corr_id: str | None = None
    content: str | None = None  # bắt buộc khi type="turn"
    attached_files: list[TurnAttachment] | None = None
