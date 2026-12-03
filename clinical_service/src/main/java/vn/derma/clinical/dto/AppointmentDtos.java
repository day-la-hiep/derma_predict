package vn.derma.clinical.dto;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * DTO của lịch hẹn, đợt bệnh và lần khám; JSON snake_case giữ nguyên như `core/` để FE không đổi.
 */
public final class AppointmentDtos {

  public static final String AI_DISCLAIMER =
      "Gợi ý của AI để hỗ trợ bác sĩ, không phải chẩn đoán y khoa.";

  private AppointmentDtos() {
  }

  /** `episodeId` tuỳ chọn: bệnh nhân đặt lịch không cần chat với AI trước. */
  public record BookAppointmentInput(@NotBlank String patientProfileId, @NotBlank String doctorId, String episodeId,
                                     @NotNull Instant scheduledAt, @NotBlank @Size(max = 1000) String reason) {
  }

  /** Một ca khám của bác sĩ; `taken` = đã có lịch còn hiệu lực, `past` = ca đã qua. */
  /** Một ca khám trong ngày; `fullDoctorIds`: bác sĩ đã đủ suất ở ca này. Giờ khám chính xác trong ca không cam kết. */
  public record SlotOutput(String start, String end, String label, boolean past, List<String> fullDoctorIds) {
  }

  public record CancelAppointmentInput(@NotBlank @Size(max = 500) String reason) {
  }

  public record ChangeEpisodeInput(@NotBlank String episodeId) {
  }

  public record AppointmentOutput(String id, String patientProfileId, String episodeId,
                                  String bodySite, String bodySiteLabel, String doctorId,
                                  String doctorName, String scheduledAt, String status,
                                  String reason, String cancelReason, String createdAt,
                                  String encounterId, String checkedInAt) {
  }

  public record PatientEpisodeOutput(String id, String bodySite, String bodySiteLabel,
                                     String status, String updatedAt, List<String> facts,
                                     boolean bookable, String notBookableReason,
                                     AppointmentOutput appointment) {
  }

  /** `ref` (document_id, chunk_id, page_start, page_end) chỉ có ở bằng chứng sách từ khi có truy vết; ca cũ là null */
  public record HypothesisEvidenceOutput(String source, String text, Map<String, Object> ref) {
  }

  public record HypothesisOutput(int rank, String diagnosisCode, String diagnosisLabel,
                                 String disease, String confidence,
                                 List<HypothesisEvidenceOutput> evidence, List<String> missing) {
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

  public record DoctorEpisodeOutput(String id, String bodySite, String bodySiteLabel, String status,
                                    String summary, String summaryAt, String urgency,
                                    List<String> redFlags, List<HypothesisOutput> hypotheses,
                                    boolean hypothesesLocked, List<ClinicalFactOutput> facts,
                                    List<ImagePredictionOutput> imagePredictions, String updatedAt,
                                    String disclaimer) {
  }

  public record DoctorAppointmentItemOutput(String id, String patientProfileId, String episodeId,
                                            String bodySite, String bodySiteLabel, String doctorId,
                                            String doctorName, String scheduledAt, String status,
                                            String reason, String cancelReason, String createdAt,
                                            String encounterId,
                                            PatientProfileDto patient, String topHypothesis, String checkedInAt) {
  }

  public record DoctorAppointmentDetailOutput(String id, String patientProfileId, String episodeId,
                                              String bodySite, String bodySiteLabel,
                                              String doctorId,
                                              String doctorName, String scheduledAt, String status,
                                              String reason, String cancelReason, String createdAt,
                                              String encounterId,
                                              PatientProfileDto patient, String topHypothesis, String checkedInAt,
                                              DoctorEpisodeOutput episode,
                                              List<IntakeFactOutput> intakeFacts,
                                              String intakeDisclaimer,
                                              List<ClinicalFactOutput> longTermFacts,
                                              List<PatientEpisodeOutput> otherEpisodes) {
  }
}
