package vn.derma.encounter.dto;

import java.util.List;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import tools.jackson.databind.PropertyNamingStrategies;
import tools.jackson.databind.annotation.JsonNaming;

/** DTO của lần khám và phiếu kết luận; JSON snake_case, riêng tổn thương / xét nghiệm giữ camelCase như form khám của FE. */
public final class EncounterDtos {

    private EncounterDtos() {
    }

    // ---- dùng chung

    public record FileDto(String fileName, String storageKey, String contentType, Long size, String createdAt, String url) {
    }

    public record PatientProfileDto(String id, String fullName, String dob, String gender, String relationship, String phone, String allergies,
            String medicalHistory) {
    }

    public record HasData(boolean hasData) {
    }

    // ---- mở lần khám (clinical gọi khi bác sĩ bắt đầu khám)

    public record OpenEncounterInput(@NotBlank String appointmentId, @NotBlank String patientProfileId, @NotBlank String doctorId) {
    }

    public record EncounterRefOutput(String id, String status) {
    }

    // ---- nháp form khám

    /** Một tổn thương trong `clinical_notes.lesions` của FE. */
    @JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record LesionInput(String id, List<String> types, List<String> colors, List<String> surfaces, String scale, List<String> shape,
            List<String> borders, List<String> distribution, List<String> sites, String length, String width, String diameter, String other,
            String count, List<String> palpation, String depth, Map<String, Object> siteNotes) {
    }

    /** Một dòng xét nghiệm trong `clinical_notes.tests` của FE. */
    @JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record TestInput(String id, String name, String specimen, String site, String date, String result,
            String description, List<String> findings, List<TestParameterInput> parameters) {
    }

    @JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
    @JsonIgnoreProperties(ignoreUnknown = true)
    public record TestParameterInput(String name, String value, String unit, String referenceRange, String flag) {
    }

    /** Ghi nhận thăm khám, giữ nguyên dạng JSON của FE; chưa lưu lần nào thì clinicalNotes null. */
    public record ClinicalNotesInput(@NotNull Map<String, Object> clinicalNotes, Map<String, Object> reportOutput) {
    }

    public record ClinicalNotesOutput(Map<String, Object> clinicalNotes, Map<String, Object> reportOutput, String updatedAt, List<PatientImageOutput> images) {
    }

    // ---- chốt

    /** `sourceFactId` trỏ tới dữ kiện lâu dài trong hồ sơ identity; null khi bác sĩ thêm mới. */
    public record FactInput(String sourceFactId, @NotBlank String factType, @NotBlank @Size(max = 255) String label, String detail) {
        public FactInput {
            detail = detail == null ? "" : detail;
        }
    }

    /** Các mục của phiếu kết luận bác sĩ đã duyệt; lưu thành cột riêng của `final_reports`. */
    public record ReportSectionsInput(String summary, String stage, String complications, String differential, String suggestedTests,
            String localTreatment, String systemicTreatment, String surgicalTreatment, String followUp, String prognosis, String prevention) {
        public ReportSectionsInput {
            summary = trim(summary);
            stage = trim(stage);
            complications = trim(complications);
            differential = trim(differential);
            suggestedTests = trim(suggestedTests);
            localTreatment = trim(localTreatment);
            systemicTreatment = trim(systemicTreatment);
            surgicalTreatment = trim(surgicalTreatment);
            followUp = trim(followUp);
            prognosis = trim(prognosis);
            prevention = trim(prevention);
        }

        private static String trim(String text) {
            return text == null ? "" : text.trim();
        }
    }

    public record FinalizeInput(@NotBlank(message = "Nhận định là bắt buộc.") String diagnosis, String notes, Boolean isReferenceCase,
            @NotBlank(message = "Cơ sở nhận định là bắt buộc.") String reasoning, @NotBlank String urgency,
            List<String> instructions, @Valid List<FactInput> facts, String diagnosisCode,
            @NotBlank(message = "Mô tả của bác sĩ là bắt buộc.") String description, ReportSectionsInput reportSections) {
        public FinalizeInput {
            notes = notes == null ? "" : notes;
            isReferenceCase = isReferenceCase != null && isReferenceCase;
            reasoning = reasoning == null ? "" : reasoning;
            description = description == null ? "" : description;
            instructions = instructions == null ? List.of() : instructions;
            facts = facts == null ? List.of() : facts;
            reportSections = reportSections == null ? new ReportSectionsInput(null, null, null, null, null, null, null, null, null, null, null) : reportSections;
        }
    }

    // ---- snapshot (bất biến sau khi chốt)

    public record SnapshotProfile(String fullName, String dob, String gender, String relationship, String phone, String allergies, String medicalHistory) {
    }

    /** `description` là mô tả của bác sĩ lúc chốt; snapshot cũ không có nên null. */
    public record Assessment(String reasoning, String urgency, List<String> instructions, String description) {
    }

    public record Snapshot(SnapshotProfile patientProfile, Assessment assessment) {
    }

    // ---- output

    public record PatientImageOutput(String id, FileDto file, String bodySite, String description, String confirmedLabel, String capturedAt) {
    }

    public record FinalReportOutput(String id, String diagnosis, String notes, boolean isReferenceCase, String doctorName, String createdAt,
            String encounterId, String diagnosisCode, Snapshot snapshot, List<PatientImageOutput> images) {
    }

    public record FinalReportItemOutput(String id, String diagnosis, String notes, boolean isReferenceCase, String doctorName, String createdAt,
            String encounterId, String diagnosisCode, Snapshot snapshot, List<PatientImageOutput> images, PatientProfileDto patient) {
    }

    /** Bệnh nhân không thấy cờ nội bộ `is_reference_case` và snapshot. */
    public record PatientFinalReportOutput(String id, String diagnosis, String notes, String doctorName, String createdAt, String encounterId) {
    }

    public record DraftFactOutput(String sourceFactId, String factType, String label, String detail) {
    }

    public record DiagnosisOptionOutput(String code, String label) {
    }

    public record EncounterDraftOutput(PatientProfileDto patient, List<DraftFactOutput> facts, String encounterId,
            String appointmentId, List<DiagnosisOptionOutput> diagnosisOptions) {
    }
}
