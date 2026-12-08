package vn.derma.clinical.dto;

import java.time.Instant;
import java.util.List;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * DTO của lịch hẹn và lần khám; JSON dùng snake_case.
 */
public final class AppointmentDtos {

  public static final String AI_DISCLAIMER =
      "Gợi ý của AI để hỗ trợ bác sĩ, không phải chẩn đoán y khoa.";

  private AppointmentDtos() {
  }

  public record BookAppointmentInput(@NotBlank String patientProfileId, @NotBlank String doctorId,
                                     @NotNull Instant scheduledAt, @NotBlank @Size(max = 1000) String reason) {
  }

  /** Một ca khám của bác sĩ; `taken` = đã có lịch còn hiệu lực, `past` = ca đã qua. */
  /** Một ca khám trong ngày; `fullDoctorIds`: bác sĩ đã đủ suất ở ca này. Giờ khám chính xác trong ca không cam kết. */
  public record SlotOutput(String start, String end, String label, boolean past, List<String> fullDoctorIds) {
  }

  public record CancelAppointmentInput(@NotBlank @Size(max = 500) String reason) {
  }

  public record AppointmentOutput(String id, String patientProfileId,
                                  String doctorId,
                                  String doctorName, String scheduledAt, String status,
                                  String reason, String cancelReason, String createdAt,
                                  String encounterId, String checkedInAt) {
  }

  public record FileDto(String fileName, String storageKey, String contentType, Long size,
                        String createdAt, String url) {
  }

  public record LabelScoreOutput(String label, String labelName, double score) {
  }

  /**
   * `fileId` giữ tên trường cũ cho FE; giá trị là khoá lưu trữ của ảnh.
   */
  public record ImagePredictionOutput(String fileId, FileDto file, List<LabelScoreOutput> topK) {
  }

  /** Dữ kiện AI trích từ mô tả lúc đặt lịch (lời kể chưa xác minh). */
  public record IntakeFactOutput(String factType, String templateLabel, String detail, String siteText, String onsetText) {
  }

  public record SourceMessageOutput(String id, String sender, String content, String createdAt) {
  }

  /** `present` false = người bệnh nói không có; vị trí và khởi phát lấy từ tổn thương/cạnh trong graph theo dõi (null khi không có). */
  public record ClinicalFactOutput(String id, String templateLabel, String factType, String detail,
                                   String verifiedAt, String createdAt, String updatedAt,
                                   List<String> sourceMessageIds,
                                   List<SourceMessageOutput> sourceMessages,
                                   boolean present, String siteText, String onsetText, String onsetAt, String lesionId, String origin) {
  }

  public record PatientProfileDto(String id, String fullName, String dob, String gender,
                                  String relationship, String phone, String allergies,
                                  String medicalHistory) {
  }

  public record DoctorAppointmentItemOutput(String id, String patientProfileId,
                                            String doctorId,
                                            String doctorName, String scheduledAt, String status,
                                            String reason, String cancelReason, String createdAt,
                                            String encounterId,
                                            PatientProfileDto patient, String checkedInAt) {
  }

  public record DoctorAppointmentDetailOutput(String id, String patientProfileId,
                                              String doctorId,
                                              String doctorName, String scheduledAt, String status,
                                              String reason, String cancelReason, String createdAt,
                                              String encounterId,
                                              PatientProfileDto patient, String checkedInAt,
                                              List<IntakeFactOutput> intakeFacts,
                                              String intakeDisclaimer,
                                              List<ClinicalFactOutput> facts,
                                              List<ClinicalFactOutput> longTermFacts) {
  }
}
