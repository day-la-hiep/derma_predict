package vn.derma.clinical.entity;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;

@Entity
@Table(name = "appointments")
public class Appointment extends BaseEntity {

    @Column(name = "patient_profile_id", nullable = false)
    public String patientProfileId;
    @Column(name = "doctor_id")
    public String doctorId;
    /** Tên hiển thị lưu sẵn lúc đặt lịch / bác sĩ nhận lịch. */
    @Column(name = "doctor_name")
    public String doctorName;
    @Column(name = "scheduled_at", nullable = false)
    public Instant scheduledAt;
    /** confirmed (đặt xong là giữ suất) | checked_in | in_progress | done | cancelled | no_show; `requested` chỉ còn trong dữ liệu trước V9. */
    @Column(nullable = false)
    public String status = "confirmed";
    @Column(nullable = false)
    public String reason = "";
    /** Giờ lễ tân check-in: thứ tự khám mặc định trong ca (FIFO), không theo giờ đặt lịch. */
    @Column(name = "checked_in_at")
    public Instant checkedInAt;
    /** Id mềm sang lần khám ở encounter service; có từ lúc bác sĩ bắt đầu khám. */
    @Column(name = "encounter_id")
    public String encounterId;
    @Column(name = "cancel_reason")
    public String cancelReason;
    @Column(name = "created_at", nullable = false)
    public Instant createdAt;
}
