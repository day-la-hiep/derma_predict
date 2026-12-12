package vn.derma.conversation.service;

public class MessageService {

    private final MessageRepository messages;
    private final ConversationRepository conversations;
    private final AiClient ai;
    private final ConversationEvents events;
    private final StoredFileRepository files;
    private final MessageFileRepository links;
    private final AttachmentStore store;
    private final ConversationMapper mapper;

    public List<MessageOutput> listForRoom(String conversationId) {
        // lấy tin nhắn của hội thoại kèm file đính kèm
    }

    public SendMessageResult send(String conversationId, AuthenticatedUser user, SendMessageInput input) {
        // lưu tin nhắn người dùng rồi gửi lượt sang ai_service
    }

    public void startFirstTurn(Conversation conversation, String content) {
        // tạo lượt trả lời đầu tiên cho hội thoại mới
    }

    public void cancel(String conversationId, String userId) {
        // đánh dấu huỷ lượt đang chạy
    }

    public void applyTurnResult(String messageId, TurnResultInput input) {
        // cập nhật tin nhắn theo kết quả lượt chat
    }
}


