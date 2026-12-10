package vn.derma.encounter.entity;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;

/** Ảnh tổn thương bác sĩ chụp trong lần khám; file nằm ở MinIO, chỉ lưu khoá và tên. */
@Entity
@Table(name = "patient_images")
public class PatientImage extends BaseEntity {

    @ManyToOne(optional = false)
    @JoinColumn(name = "encounter_id")
    public Encounter encounter;
    @Column(name = "storage_key", nullable = false)
    public String storageKey;
    @Column(name = "file_name", nullable = false)
    public String fileName = "";
    @Column(name = "content_type")
    public String contentType;
    @Column(name = "body_site", nullable = false)
    public String bodySite = "";
    @Column(nullable = false)
    public String description = "";
    @Column(name = "confirmed_label")
    public String confirmedLabel;
    @Column(name = "captured_at")
    public Instant capturedAt;
}
