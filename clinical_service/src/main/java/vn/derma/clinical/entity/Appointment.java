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
    /** null khi đặt lịch không qua chat: bác sĩ gắn đợt sau hoặc đợt được tạo lúc bắt đầu khám. */
    @Column(name = "episode_id")
    public String episodeId;
    @Column(name = "doctor_id")
    public String doctorId;
    /** Tên hiển thị lưu sẵn lúc đặt lịch / bác sĩ nhận lịch. */
    @Column(name = "doctor_name")
    public String doctorName;
    @Column(name = "scheduled_at", nullable = false)
    public Instant scheduledAt;
    /** requested | confirmed | checked_in | in_progress | done | cancelled | no_show */
    @Column(nullable = false)
    public String status = "requested";
    @Column(nullable = false)
    public String reason = "";
    /** Dữ kiện AI trích từ `reason` (JSON list), chỉ hiển thị cho bác sĩ; trích lỗi thì để rỗng. */
    @Column(name = "intake_facts", nullable = false)
    public String intakeFacts = "[]";
    @Column(name = "cancel_reason")
    public String cancelReason;
    @Column(name = "created_at", nullable = false)
    public Instant createdAt;
}
