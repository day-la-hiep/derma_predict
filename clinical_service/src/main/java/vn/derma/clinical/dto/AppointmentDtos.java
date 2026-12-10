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

  private AppointmentDtos() {
  }

  public record BookAppointmentInput(@NotBlank String patientProfileId, @NotBlank String doctorId,
                                     @NotNull Instant scheduledAt, @NotBlank @Size(max = 1000) String reason) {
  }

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

  /** `url` là link tạm (presigned) tới MinIO, hết hạn sau vài giờ nên FE không lưu lại. */
  public record AppointmentImageOutput(String id, String fileName, String contentType, String url, String createdAt) {
  }

  /** Dị ứng, tiền sử, thuốc đang dùng do bệnh nhân khai ở hồ sơ. */
  public record LongTermFactOutput(String id, String factType, String templateLabel, String detail, String verifiedAt) {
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
                                              List<LongTermFactOutput> longTermFacts, List<AppointmentImageOutput> images) {
  }
}
