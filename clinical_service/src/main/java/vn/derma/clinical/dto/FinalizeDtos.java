package vn.derma.clinical.dto;

import java.util.List;

import com.fasterxml.jackson.annotation.JsonAlias;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import vn.derma.clinical.dto.AppointmentDtos.FileDto;
import vn.derma.clinical.dto.AppointmentDtos.ImagePredictionOutput;
import vn.derma.clinical.dto.AppointmentDtos.PatientProfileDto;

/** DTO báo cáo kết luận; JSON snake_case giữ như `core/`. Snapshot dùng chung một bộ record cho lưu DB và trả FE (URL ảnh chỉ điền lúc trả). */
public final class FinalizeDtos {

    private FinalizeDtos() {
    }

    /** `siteText`/`onsetText` tuỳ chọn: bác sĩ sửa dữ kiện nguồn thì giữ vị trí/khởi phát của nguồn khi để trống. */
    public record FactInput(String sourceFactId, @NotBlank String factType, @NotBlank @Size(max = 255) String label, String detail, String siteText, String onsetText) {
        public FactInput {
            detail = detail == null ? "" : detail;
        }
    }

    /** `fileId` là khoá lưu trữ (storage_key) của ảnh; tên trường giữ nguyên để FE không đổi. */
    public record PatientImageInput(@NotBlank String fileId, String bodySite, String description, String confirmedLabel) {
        public PatientImageInput {
            bodySite = bodySite == null ? "" : bodySite;
            description = description == null ? "" : description;
        }
    }

    /** Một form cho cả chốt ca tư vấn và chốt lần khám; `diagnosisCode` chỉ bắt buộc với lần khám. */
    public record FinalizeInput(@NotBlank(message = "Nhận định là bắt buộc.") String diagnosis, String notes, Boolean isReferenceCase,
            @NotBlank(message = "Cơ sở nhận định là bắt buộc.") String reasoning, @NotBlank String urgency,
            List<String> instructions, @Valid List<FactInput> facts, @Valid List<PatientImageInput> images, String diagnosisCode,
            @NotBlank(message = "Mô tả của bác sĩ là bắt buộc.") String description) {
        public FinalizeInput {
            notes = notes == null ? "" : notes;
            isReferenceCase = isReferenceCase != null && isReferenceCase;
            reasoning = reasoning == null ? "" : reasoning;
            description = description == null ? "" : description;
            instructions = instructions == null ? List.of() : instructions;
            facts = facts == null ? List.of() : facts;
            images = images == null ? List.of() : images;
        }
    }

    // ---- snapshot (bất biến sau khi chốt)

    public record SnapshotMessage(String id, String sender, String content, String createdAt, List<FileDto> files) {
    }

    public record SnapshotProvenance(SnapshotMessage message) {
    }

    /** Các trường sau `provenances` đều tuỳ chọn (snapshot cũ không có nên null); `present` false = người bệnh nói không có. */
    public record SnapshotFact(String factType, String label, String detail, String origin, List<SnapshotProvenance> provenances,
            String siteText, String onsetText, String onsetAt, @JsonAlias({"kg_node_id", "kbId", "kb_id"}) String graphId, Boolean present) {
    }

    public record SnapshotProfile(String fullName, String dob, String gender, String relationship, String phone, String allergies, String medicalHistory) {
    }

    /** `description` là mô tả của bác sĩ lúc chốt; snapshot cũ không có nên null. */
    public record Assessment(String reasoning, String urgency, List<String> instructions, String description) {
    }

    public record Snapshot(SnapshotProfile patientProfile, Assessment assessment, List<SnapshotFact> clinicalFacts, List<SnapshotFact> removedFacts) {
    }

    // ---- output

    public record PatientImageOutput(String id, FileDto file, String bodySite, String description, String confirmedLabel, String capturedAt) {
    }

    public record FinalReportOutput(String id, String diagnosis, String notes, boolean isReferenceCase, String doctorName, String createdAt,
            String consultationSessionId, String conversationId, String encounterId, String diagnosisCode, Snapshot snapshot, List<PatientImageOutput> images) {
    }

    public record FinalReportItemOutput(String id, String diagnosis, String notes, boolean isReferenceCase, String doctorName, String createdAt,
            String consultationSessionId, String conversationId, String encounterId, String diagnosisCode, Snapshot snapshot, List<PatientImageOutput> images,
            PatientProfileDto patient) {
    }

    /** Bệnh nhân không thấy cờ nội bộ `is_reference_case` và snapshot. */
    public record PatientFinalReportOutput(String id, String diagnosis, String notes, String doctorName, String createdAt, String encounterId) {
    }

    public record DraftFactOutput(String sourceFactId, String factType, String label, String detail, String origin, List<SnapshotProvenance> provenances,
            String siteText, String onsetText, String onsetAt, boolean present) {
    }

    /** Gợi ý từ graph bệnh nhân và graph, chỉ để bác sĩ tham khảo, không phải chẩn đoán. */

    public record DiagnosisOptionOutput(String code, String label) {
    }

    public record EncounterDraftOutput(PatientProfileDto patient, List<DraftFactOutput> facts, String encounterId,
            String appointmentId, List<ImagePredictionOutput> images, List<DiagnosisOptionOutput> diagnosisOptions) {
    }

    /** Dữ kiện nhập ở form khám, giữ nguyên dạng JSON của FE; nháp chưa có thì examInput null. */
    public record ExamDraftInput(@jakarta.validation.constraints.NotNull java.util.Map<String, Object> examInput, java.util.Map<String, Object> reportOutput) {
    }

    public record ExamDraftOutput(java.util.Map<String, Object> examInput, java.util.Map<String, Object> reportOutput, String updatedAt) {
    }

}
