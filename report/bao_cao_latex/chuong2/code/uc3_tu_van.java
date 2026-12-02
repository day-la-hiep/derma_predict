// Biểu đồ lớp chi tiết 2.4.3 - Tư vấn trực tiếp và gọi video với bác sĩ
// Nguồn: hinh/chi_tiet_consultation_service_bac_si_tu_van.jpg
// Chữ ký hàm giữ nguyên như biểu đồ; thân hàm chỉ ghi chú luồng xử lý.
// File minh hoạ: ConversationController (public), MessageService,
// VideoCallController, VideoCallService.

public class ConversationController {

    private MessageService messageService;

    public ConversationController() {
        // Nhận MessageService do Spring inject.
        // Không giữ trạng thái, chỉ chuyển tiếp lời gọi xuống service.
    }

    public Message sendMessage(String conversationId, String message) {
        // Nhận id kênh follow-up và nội dung tin nhắn.
        // Lấy user hiện tại từ token, kiểm tra kênh đang mở.
        // Gọi messageService.send(conversationId, message, user).
        // Trả về Message vừa lưu (sender = bác sĩ/bệnh nhân).
    }

    public Message[] listMessage(User u, String conversationId) {
        // Nhận user đang đăng nhập và id kênh follow-up.
        // Kiểm tra user thuộc kênh, gọi messageService.listForRoom(conversationId).
        // Trả về mảng Message theo thời gian tăng dần.
    }
}

class MessageService {

    private MessageRepository messageRepository;

    public MessageService() {
        // Khởi tạo service không trạng thái.
        // Repository được inject qua constructor.
    }

    public Message send(String conversationId, String message, User u) {
        // Nhận id kênh, nội dung và user gửi.
        // Xác định sender (bác sĩ/bệnh nhân) từ user.
        // Lưu Message(status = done) rồi phát sự kiện SSE message.created.
        // Trả về Message vừa lưu.
    }

    public Message[] listForRoom(String conversationId) {
        // Nhận id kênh follow-up.
        // Đọc toàn bộ Message của kênh theo thời gian.
        // Ghép file đính kèm và thông tin cuộc gọi liên quan.
        // Trả về mảng Message cho giao diện chat.
    }
}

class VideoCallController {

    private VideoCallService videoCallService;

    public VideoCallController() {
        // Nhận VideoCallService do Spring inject.
        // Không giữ trạng thái, chỉ chuyển tiếp lời gọi.
    }

    public VideoCall start(User u, String conversationId) {
        // Nhận user khởi tạo và id kênh follow-up.
        // Gọi videoCallService.start(u.getId(), conversationId).
        // Trả về VideoCall trạng thái "pending" kèm roomId.
    }

    public VideoCall acceptCall(String conversationId, String callId) {
        // Nhận id kênh và id cuộc gọi cần chấp nhận.
        // Lấy user hiện tại từ token rồi gọi videoCallService.accept(callId, userId).
        // Trả về VideoCall đã chuyển "ongoing".
    }

    public VideoCall end(User u, String callId) {
        // Nhận user kết thúc và id cuộc gọi.
        // Gọi videoCallService.end(callId, u.getId()).
        // Trả về VideoCall đã chuyển "ended".
    }
}

class VideoCallService {

    private VideoCallRepository videoCallRepository;

    public VideoCallService() {
        // Khởi tạo service không trạng thái.
        // Repository được inject qua constructor.
    }

    public VideoCall start(String userId, String conversationId) {
        // Nhận id người gọi và id kênh follow-up.
        // Kiểm tra kênh đang mở, tạo VideoCall(status = pending, roomId).
        // Phát call.ringing qua Redis cho phía còn lại.
        // Trả về VideoCall vừa tạo.
    }

    public VideoCall accept(String callId, String userId) {
        // Nhận id cuộc gọi và id người nhận.
        // Kiểm tra cuộc gọi đang "pending" và user thuộc kênh.
        // Đổi trạng thái "ongoing", lưu startedAt, phát call.accepted.
        // Trả về VideoCall sau cập nhật.
    }

    public VideoCall end(String callId, String userId) {
        // Nhận id cuộc gọi và id người kết thúc.
        // Đổi trạng thái "ended", lưu endedAt.
        // Phát call.ended và lưu tin nhắn hệ thống.
        // Trả về VideoCall sau cập nhật.
    }
}
