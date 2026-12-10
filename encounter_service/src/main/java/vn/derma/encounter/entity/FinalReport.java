package vn.derma.encounter.entity;

import java.time.Instant;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.OneToOne;
import jakarta.persistence.Table;

/** Phiếu kết luận đã chốt của một lần khám; không sửa sau khi lưu (snapshot hồ sơ bất biến). */
@Entity
@Table(name = "final_reports")
public class FinalReport extends BaseEntity {

    @OneToOne(optional = false)
    @JoinColumn(name = "encounter_id")
    public Encounter encounter;
    /** Tên bác sĩ lưu sẵn lúc chốt để khỏi gọi identity mỗi lần liệt kê. */
    @Column(name = "doctor_name")
    public String doctorName;
    @Column(nullable = false)
    public String diagnosis;
    @Column(name = "diagnosis_code", nullable = false)
    public String diagnosisCode;
    /** Toàn văn phiếu 10 mục ghép từ các mục bên dưới, để hiển thị và in. */
    @Column(nullable = false)
    public String notes = "";
    @Column(name = "is_reference_case", nullable = false)
    public boolean referenceCase;
    /** JSON `Snapshot` (hồ sơ hành chính, dị ứng/tiền sử, nhận định) chụp lúc chốt. */
    public String snapshot;
    public String summary = "";
    public String stage = "";
    public String complications = "";
    public String differential = "";
    @Column(name = "suggested_tests")
    public String suggestedTests = "";
    @Column(name = "local_treatment")
    public String localTreatment = "";
    @Column(name = "systemic_treatment")
    public String systemicTreatment = "";
    @Column(name = "surgical_treatment")
    public String surgicalTreatment = "";
    @Column(name = "follow_up")
    public String followUp = "";
    public String prognosis = "";
    public String prevention = "";
    @Column(name = "created_at", nullable = false)
    public Instant createdAt;

}
