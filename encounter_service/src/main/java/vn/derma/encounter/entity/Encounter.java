package vn.derma.encounter.entity;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

import jakarta.persistence.CascadeType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.OneToMany;
import jakarta.persistence.OneToOne;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;
import vn.derma.encounter.common.AppException;

/** Gốc aggregate lần khám: tổn thương, xét nghiệm và phiếu kết luận chỉ được thêm/sửa qua các hàm của lớp này. */
@Entity
@Table(name = "encounters")
public class Encounter extends BaseEntity {

    public static final int MAX_IMAGES = 3;

    /** Id mềm sang lịch hẹn ở clinical; mỗi lịch có đúng một lần khám. */
    @Column(name = "appointment_id", nullable = false)
    public String appointmentId;
    @Column(name = "patient_profile_id", nullable = false)
    public String patientProfileId;
    @Column(name = "doctor_id")
    public String doctorId;
    /** open | closed */
    @Column(nullable = false)
    public String status = "open";
    @Column(name = "opened_at", nullable = false)
    public Instant openedAt;
    @Column(name = "closed_at")
    public Instant closedAt;
    /** Ghi nhận thăm khám ngoài tổn thương và xét nghiệm (hỏi bệnh, triệu chứng, toàn thân, nhận định...), giữ nguyên JSON của FE. */
    @Column(name = "clinical_notes")
    public String clinicalNotes;
    /** Phiếu kết luận đang soạn và trạng thái gợi ý AI (JSON của FE); chưa phải kết luận đã xác nhận. */
    @Column(name = "report_draft")
    public String reportDraft;
    @Column(name = "draft_updated_at")
    public Instant draftUpdatedAt;

    @OneToMany(mappedBy = "encounter", cascade = CascadeType.ALL, orphanRemoval = true)
    @OrderBy("sortOrder")
    public List<ExamLesion> lesions = new ArrayList<>();

    @OneToMany(mappedBy = "encounter", cascade = CascadeType.ALL, orphanRemoval = true)
    @OrderBy("sortOrder")
    public List<TestResult> tests = new ArrayList<>();

    @OneToMany(mappedBy = "encounter", cascade = CascadeType.ALL, orphanRemoval = true)
    @OrderBy("capturedAt")
    public List<PatientImage> images = new ArrayList<>();

    @OneToOne(mappedBy = "encounter", cascade = CascadeType.ALL)
    public FinalReport report;

    public boolean isOpen() {
        return "open".equals(status);
    }

    /** Lưu nháp thay toàn bộ danh sách: form khám luôn gửi đủ các dòng đang hiển thị. */
    public void saveDraft(String clinicalNotes, List<ExamLesion> newLesions, List<TestResult> newTests, String reportDraft) {
        if (!isOpen()) {
            throw AppException.conflict("Lần khám đã chốt, không lưu nháp được nữa.");
        }
        this.clinicalNotes = clinicalNotes;
        if (reportDraft != null) {
            this.reportDraft = reportDraft;
        }
        lesions.clear();
        for (ExamLesion lesion : newLesions) {
            lesion.encounter = this;
            lesion.sortOrder = lesions.size();
            lesions.add(lesion);
        }
        tests.clear();
        for (TestResult test : newTests) {
            test.encounter = this;
            test.sortOrder = tests.size();
            tests.add(test);
        }
        draftUpdatedAt = Instant.now();
    }

    /** Ảnh chỉ thêm khi lần khám còn mở; giới hạn số ảnh như đầu vào của CNN. */
    public void addImage(PatientImage image) {
        if (!isOpen()) {
            throw AppException.conflict("Lần khám đã chốt, không thêm ảnh được nữa.");
        }
        if (images.size() >= MAX_IMAGES) {
            throw AppException.invalid("Mỗi lần khám tối đa " + MAX_IMAGES + " ảnh.");
        }
        image.encounter = this;
        image.capturedAt = Instant.now();
        images.add(image);
    }

    public PatientImage removeImage(String imageId) {
        if (!isOpen()) {
            throw AppException.conflict("Lần khám đã chốt, không xoá ảnh được nữa.");
        }
        PatientImage image = images.stream().filter(i -> i.id.equals(imageId)).findFirst().orElseThrow(() -> AppException.notFound("ảnh"));
        images.remove(image);
        return image;
    }

    /** Chốt: gắn phiếu kết luận và đóng lần khám trong cùng một lần lưu aggregate. */
    public void close(FinalReport finalReport) {
        if (!isOpen() || report != null) {
            throw AppException.conflict("Lần khám này đã được chốt.");
        }
        finalReport.encounter = this;
        report = finalReport;
        status = "closed";
        closedAt = Instant.now();
    }
}
