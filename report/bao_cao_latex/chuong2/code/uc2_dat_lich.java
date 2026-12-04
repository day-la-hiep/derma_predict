// Biểu đồ lớp chi tiết 2.4.2 - Đặt lịch hẹn và tiếp nhận lần khám
// Nguồn: hinh/chi_tiet_clinical_service_dat_lich_kham.jpg
// Chữ ký hàm giữ nguyên như biểu đồ; thân hàm chỉ ghi chú luồng xử lý.
// File minh hoạ gồm 2 lớp: AppointmentController (public) và AppointmentService.

public class AppointmentController {

    private AppointmentService appointmentService;

    public AppointmentController() {
        // Nhận AppointmentService do Spring inject.
        // Không giữ trạng thái nghiệp vụ, chỉ chuyển tiếp lời gọi.
        // Mọi kiểm tra dữ liệu nằm ở tầng service.
    }

    public PatientEpisode[] listEpisodes(User u, String profileId) {
        // Nhận user đang đăng nhập và profileId của hồ sơ cần xem.
        // Gọi appointmentService.listEpisodes(u.getId(), profileId).
        // Trả về mảng PatientEpisode gồm đợt bệnh, giả thuyết AI, mức khẩn cấp.
    }

    public Appointment book(User u) {
        // Nhận user bệnh nhân từ token.
        // Đọc body (episodeId, scheduledAt, reason) và kiểm tra hồ sơ thuộc user.
        // Gọi appointmentService.book(u), trả về Appointment trạng thái "requested".
    }

    public Appointment[] listForDoctor(User u, String status, Timestamp start, Timestamp end) {
        // Nhận user bác sĩ, bộ lọc trạng thái và khoảng thời gian start/end.
        // Gọi appointmentService.listForDoctor(u.getId(), start, end, status).
        // Trả về mảng Appointment cho màn hình "Ca khám".
    }

    public Appointment confirm(User u, String id) {
        // Nhận user bác sĩ và id lịch hẹn cần xác nhận.
        // Gọi appointmentService.confirm(u.getId(), id).
        // Trả về Appointment đã gán bác sĩ, trạng thái "confirmed".
    }

    public Appointment start(User u, String id) {
        // Nhận user bác sĩ và id lịch hẹn đã xác nhận.
        // Gọi appointmentService.startEncounter(u.getId(), id).
        // Trả về Appointment kèm encounter vừa mở, trạng thái "in_progress".
    }

    public void cancelByDoctor(User u, String id) {
        // Nhận user bác sĩ, id lịch hẹn và lý do huỷ trong body.
        // Gọi appointmentService.cancelByDoctor(u.getId(), id, reason).
        // Không trả dữ liệu; lịch chuyển "cancelled", đợt bệnh được mở lại.
    }

    public Appointment[] listMine(User u) {
        // Nhận user bệnh nhân đang đăng nhập.
        // Gọi appointmentService.listMine(u.getId()).
        // Trả về mảng Appointment của mọi hồ sơ thuộc user, mới nhất trước.
    }

    public void cancelMine(User u, String id, String body) {
        // Nhận user bệnh nhân, id lịch hẹn và lý do huỷ trong body.
        // Kiểm tra lịch thuộc user rồi gọi service huỷ lịch.
        // Không trả dữ liệu; lịch chuyển "cancelled" kèm lý do.
    }

    public Appointment detail(User u, String id) {
        // Nhận user (bác sĩ hoặc bệnh nhân) và id lịch hẹn.
        // Gọi appointmentService.detail(u.getId(), id).
        // Trả về Appointment kèm hồ sơ, encounter và tin nhắn liên quan.
    }
}

class AppointmentService {

    private AppointmentRepository appointmentRepository;
    private EncounterRepository encounter;

    public AppointmentService() {
        // Khởi tạo service không trạng thái.
        // Repository được inject qua constructor/field.
        // Nghiệp vụ đặt lịch, xác nhận, khám nằm trong các hàm bên dưới.
    }

    public Appointment book(User u) {
        // Nhận user bệnh nhân; đọc episodeId, scheduledAt, reason từ body.
        // Kiểm tra hồ sơ thuộc user, đợt bệnh đang mở và đủ điều kiện đặt lịch.
        // Lưu Appointment(status = requested) rồi cập nhật tóm tắt đợt bệnh.
        // Trả về Appointment vừa lưu.
    }

    public Appointment detail(String doctorId, String id) {
        // Nhận id bác sĩ và id lịch hẹn.
        // Đọc Appointment và kiểm tra lịch thuộc bác sĩ.
        // Ghép hồ sơ bệnh nhân, Encounter và tin nhắn liên quan.
        // Trả về Appointment đầy đủ cho màn hình chi tiết ca khám.
    }

    public Appointment confirm(String doctorId, String id) {
        // Nhận id bác sĩ và id lịch hẹn đang chờ.
        // Chỉ xác nhận lịch trạng thái "requested"; gán doctorId, doctorName.
        // Lưu Appointment(status = confirmed).
        // Trả về Appointment sau khi cập nhật.
    }

    public void cancelByDoctor(String doctorId, String appointmentId, String reason) {
        // Nhận id bác sĩ, id lịch hẹn và lý do huỷ.
        // Kiểm tra lịch thuộc bác sĩ và còn hiệu lực.
        // Lưu Appointment(status = cancelled, cancelReason).
        // Không trả dữ liệu; đợt bệnh được mở lại để đặt lịch khác.
    }

    public void startEncounter(String doctorId, String id) {
        // Nhận id bác sĩ và id lịch hẹn đã xác nhận.
        // Tạo Encounter(status = open) gắn với lịch, đổi lịch sang "in_progress".
        // Gọi consultation_service mở kênh follow-up cho bệnh nhân.
        // Không trả dữ liệu; encounterId được trả kèm ở tầng controller.
    }

    public PatientEpisode[] listEpisodes(String userId, String profileId) {
        // Nhận id người dùng và id hồ sơ bệnh nhân.
        // Kiểm tra hồ sơ thuộc người dùng qua identity_service.
        // Đọc các ClinicalEpisode của hồ sơ kèm giả thuyết AI.
        // Trả về mảng PatientEpisode cho tab "Đang theo dõi".
    }

    public Appointment[] listForDoctor(String doctorId, Timestamp start, Timestamp end, String status) {
        // Nhận id bác sĩ, khoảng thời gian và bộ lọc trạng thái.
        // Truy vấn Appointment theo bác sĩ, thời gian, trạng thái.
        // Ghép tên bệnh nhân, hồ sơ và encounter tương ứng.
        // Trả về mảng Appointment cho màn hình "Ca khám".
    }
}
