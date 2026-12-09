package vn.derma.clinical.entity;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;

/** Báo cáo kết luận; dòng `draft` là nháp dữ kiện khám của lần khám đang mở, chốt rồi (`final`) thì không sửa (snapshot bất biến). */
@Entity
@Table(name = "final_reports")
public class FinalReport extends BaseEntity {

    @Column(name = "patient_profile_id", nullable = false)
    public String patientProfileId;
    @Column(name = "doctor_id")
    public String doctorId;
    @Column(name = "doctor_name")
    public String doctorName;
    @Column(nullable = false)
    public String diagnosis;
    @Column(nullable = false)
    public String notes = "";
    @Column(name = "is_reference_case", nullable = false)
    public boolean referenceCase;
    @Column(name = "consultation_session_id")
    public String consultationSessionId;
    @Column(name = "conversation_id")
    public String conversationId;
    @Column(name = "encounter_id")
    public String encounterId;
    @Column(name = "diagnosis_code")
    public String diagnosisCode;
    /** JSON `FinalReportSnapshot` (hồ sơ, nhận định, fact kèm nguồn); null với báo cáo cũ. */
    public String snapshot;
    @Column(name = "created_at", nullable = false)
    public Instant createdAt;
    /** draft | final; danh sách báo cáo chỉ lấy final. */
    @Column(nullable = false)
    public String status = "final";
    /** JSON các trường bác sĩ nhập ở form khám (DiagnosisInput của FE), giữ nguyên để mở lại nháp và lưu kèm báo cáo. */
    @Column(name = "exam_input")
    public String examInput;
    /** JSON phiếu kết luận đang soạn và trạng thái gợi ý AI; chưa phải kết luận đã xác nhận. */
    @Column(name = "report_output")
    public String reportOutput;
    @Column(name = "updated_at")
    public Instant updatedAt;
}
