package vn.derma.clinical.entity;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Table;

/** Ảnh bệnh nhân gửi kèm lịch hẹn; không xoá/sửa được sau khi gửi nên bác sĩ luôn thấy đúng ảnh đã nhận. */
@Entity
@Table(name = "appointment_images")
public class AppointmentImage extends BaseEntity {

    @Column(name = "appointment_id", nullable = false)
    public String appointmentId;
    @Column(name = "storage_key", nullable = false)
    public String storageKey;
    @Column(name = "file_name", nullable = false)
    public String fileName = "";
    @Column(name = "content_type", nullable = false)
    public String contentType;
    @Column(name = "created_at", nullable = false)
    public Instant createdAt;
}
