// Biểu đồ lớp chi tiết 2.4.1 - Hỏi đáp với chatbot tiền chẩn đoán
// Nguồn: hinh/chi_tiet_consultation_service_hoi_dap_chatbot.jpg
// Chữ ký hàm giữ nguyên như biểu đồ; thân hàm chỉ ghi chú luồng xử lý.
// File minh hoạ: ConversationController (public), MessageService, ConversationService.

public class ConversationController {

    private MessageService messageService;

    public ConversationController() {
        // Nhận MessageService do Spring inject.
        // Không giữ trạng thái, chỉ chuyển tiếp lời gọi xuống service.
    }

    public Message[] listMessages(User user, String id) {
        // Nhận user đang đăng nhập và id hội thoại.
        // Kiểm tra hội thoại thuộc user, gọi messageService.listForRoom(id).
        // Trả về mảng Message kèm file đính kèm, sắp theo thời gian tăng dần.
    }

    public Message sendMessage(User user, String id, Message message) {
        // Nhận user, id hội thoại và nội dung tin nhắn (kèm file nếu có).
        // Gọi messageService.send(id, user, message).
        // Trả về Message vừa lưu, kèm tin assistant đang chờ xử lý.
    }

    public void cancel(User user, String id) {
        // Nhận user và id hội thoại đang có lượt chạy.
        // Gọi messageService.cancel(id, user.getId()).
        // Không trả dữ liệu; lượt hiện tại dừng, tin assistant chuyển "cancelled".
    }

    public Conversation create(User user) {
        // Nhận user tạo hội thoại mới.
        // Tạo Conversation(kind = ai_chat) với model mặc định.
        // Lưu bản ghi và trả về Conversation vừa tạo.
    }

    public Conversation[] list(User u) {
        // Nhận user cần xem danh sách hội thoại.
        // Gọi conversationService.list(u.getId()).
        // Trả về mảng Conversation của user, mới cập nhật trước.
    }
}

class MessageService {

    private MessageRepository messageRepository;

    public MessageService() {
        // Khởi tạo service không trạng thái.
        // Repository và client AI được inject qua constructor.
    }

    public Message send(String conversationId, User user, Message message) {
        // Nhận id hội thoại, user gửi và nội dung tin nhắn.
        // Kiểm tra quyền truy cập, lưu Message(status = done).
        // Tạo tin assistant(status = queued) rồi gọi AiService.startTurn.
        // Trả về Message của người dùng sau khi lưu.
    }

    public Message[] listForRoom(String conversationId) {
        // Nhận id hội thoại.
        // Đọc toàn bộ Message theo thời gian tăng dần.
        // Ghép file đính kèm và thông tin video call nếu có.
        // Trả về mảng Message cho giao diện chat.
    }

    public void cancel(String conversationId, String userId) {
        // Nhận id hội thoại và id người dùng.
        // Kiểm tra quyền, lấy tin assistant đang chạy.
        // Gọi AiService.cancelTurn và đánh dấu tin "cancelled".
        // Không trả dữ liệu.
    }

    public void applyTurnResult(String messageId) {
        // Nhận id tin nhắn assistant do worker trả về.
        // Đọc nội dung, trạng thái và metadata của lượt chạy.
        // Cập nhật Message rồi phát sự kiện cho SSE.
        // Không trả dữ liệu.
    }
}

class ConversationService {

    private ConversationRepository conversationRepository;

    public ConversationService() {
        // Khởi tạo service không trạng thái.
        // Repository được inject qua constructor.
    }

    public Conversation[] list(String userId) {
        // Nhận id người dùng.
        // Truy vấn hội thoại AI của user theo thời gian cập nhật.
        // Trả về mảng Conversation kèm tin nhắn mới nhất.
    }
}
