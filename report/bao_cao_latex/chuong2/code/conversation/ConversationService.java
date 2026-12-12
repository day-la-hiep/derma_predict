package vn.derma.conversation.service;

public class ConversationService {

    private final ConversationRepository conversations;
    private final MessageService messages;
    private final ConversationMapper mapper;

    public List<ModelOption> listModels() {
        // trả danh sách model chat trong cấu hình
    }

    public List<ModelOption> listImageModels() {
        // trả danh sách model ảnh trong cấu hình
    }

    public List<ConversationOutput> list(String userId) {
        // lấy hội thoại của người dùng
    }

    public ConversationOutput create(String userId, CreateConversationInput input) {
        // tạo hội thoại với model mặc định
    }
}