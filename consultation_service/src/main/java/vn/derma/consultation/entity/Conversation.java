package vn.derma.consultation.entity;

import java.time.Instant;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;

/** Entity JPA dùng field public (như identity) để khỏi viết getter/setter. */
@Entity
@Table(name = "conversations")
public class Conversation {

    @Id
    public String id;
    @Column(name = "user_id", nullable = false)
    public String userId;
    /** Chỉ kênh theo dõi (doctor_followup) có; chat AI không gắn hồ sơ (null, hội thoại cũ còn giá trị nhưng không dùng). */
    @Column(name = "patient_profile_id")
    public String patientProfileId;
    @Column(nullable = false)
    public String title = "";
    @Column(nullable = false)
    public String model;
    @Column(name = "image_model", nullable = false)
    public String imageModel = "efficientnet-b0";
    /** Chỉ tạo ai_chat; doctor_followup còn để phân biệt dữ liệu lịch sử. */
    @Column(nullable = false)
    public String kind = "ai_chat";
    @Column(name = "encounter_id")
    public String encounterId;
    @Column(name = "doctor_id")
    public String doctorId;
    /** Giữ hạn kênh cũ để bảo toàn dữ liệu lịch sử; không còn mở kênh. */
    @Column(name = "followup_until")
    public Instant followupUntil;
    @Column(name = "created_at", nullable = false)
    public Instant createdAt;
    @Column(name = "updated_at", nullable = false)
    public Instant updatedAt;

    @PrePersist
    void onCreate() {
        if (id == null) {
            id = UUID.randomUUID().toString();
        }
        createdAt = createdAt == null ? Instant.now() : createdAt;
        updatedAt = createdAt;
    }

    @PreUpdate
    void onUpdate() {
        updatedAt = Instant.now();
    }
}
