// Biểu đồ lớp chi tiết 2.4.4 - Chốt báo cáo kết luận
// Nguồn: hinh/clinical_service_uc5.jpg
// Chữ ký hàm giữ nguyên như biểu đồ; thân hàm chỉ ghi chú luồng xử lý.
// File minh hoạ: FinalizeController (public), FinalizeReportService.

public class FinalizeController {

    private FinalizeReportService service;
    private IdentityClient identity;

    public FinalizeController() {
        // Nhận FinalizeReportService và IdentityClient do Spring inject.
        // Không giữ trạng thái, chỉ kiểm tra quyền rồi chuyển tiếp.
    }

    public JSON finalizeEncounter(AuthenticatedUser user, String encounterId, JSON body) {
        // Nhận bác sĩ đang đăng nhập, id lần khám và body kết luận.
        // Kiểm tra encounter thuộc bác sĩ, lấy doctorName qua IdentityClient.
        // Gọi service.finalizeEncounter(encounterId, doctorId, doctorName, body).
        // Trả về JSON báo cáo kết luận vừa lưu.
    }

    public JSON draftForEncounter(AuthenticatedUser user, String encounterId) {
        // Nhận bác sĩ và id lần khám cần lấy bản nháp.
        // Kiểm tra quyền, đọc dữ kiện lâm sàng và gợi ý của AI.
        // Trả về JSON bản nháp để điền sẵn form kết luận.
    }

    public String doctorName(AuthenticatedUser user) {
        // Nhận user bác sĩ từ token.
        // Gọi IdentityClient.getUser(user.getId()).
        // Trả về họ tên bác sĩ để ghi vào báo cáo.
    }
}

class FinalizeReportService {

    private FinalizeReportRepository reports;
    private PatientImageRepository images;
    private ClinicalFactRepository facts;
    private ClinicalProvenanceRepository provenances;
    private ClinicalEpisodeRepository episodes;
    private AppointmentRepository appointments;
    private EncounterRepository encounters;
    private AppointmentService appointmentService;
    private KnowledgeClient knowledge;
    private AiClient ai;

    public FinalizeReportService() {
        // Khởi tạo service không trạng thái.
        // Các repository và client được inject qua constructor.
    }

    public FinalizeReport finalizeEncounter(String encounterId, String doctorId, String doctorName, Object... body) {
        // Nhận id lần khám, bác sĩ và body (chẩn đoán, ghi chú, dữ kiện, ảnh).
        // Kiểm tra encounter đang mở và chưa có báo cáo; gọi AI trích xuất dữ kiện mới.
        // Lưu FinalizeReport kèm PatientImage và snapshot dữ kiện.
        // Đóng encounter, mở kênh follow-up rồi trả về báo cáo.
    }

    public void closeEncounter(String encounterId, String appointmentId, ProfileDetail profile) {
        // Nhận id lần khám, id lịch hẹn và hồ sơ bệnh nhân.
        // Chuyển Encounter sang "closed", cập nhật lịch hẹn tương ứng.
        // Gọi consultation_service mở kênh follow-up 30 ngày.
        // Không trả dữ liệu.
    }

    public void publish(FinalizeReport report) {
        // Nhận báo cáo kết luận vừa lưu.
        // Gửi dữ kiện sang knowledge_service (index_case, sync_case).
        // Phát sự kiện cập nhật đồ thị hành trình bệnh nhân.
        // Không trả dữ liệu.
    }
}
