import type { ClinicalFact, FinalizeDraft, PatientProfile } from "@/features/doctor";

export type AppointmentStatus = "requested" | "confirmed" | "checked_in" | "in_progress" | "done" | "cancelled" | "no_show";

export interface Doctor {
  id: string;
  fullName: string;
  description: string;
}

/** Ca khám 30 phút của một bác sĩ; `start` là ISO, `label` là giờ bắt đầu theo giờ Việt Nam ("08:30") */
/** Một ca khám trong ngày; bác sĩ đã đủ suất ở ca này thì không hiện cho bệnh nhân chọn */
export interface Slot {
  start: string;
  end: string;
  label: string;
  past: boolean;
  fullDoctorIds: string[];
}

/** Dữ kiện AI trích từ mô tả lúc đặt lịch: lời kể chưa xác minh, chỉ bác sĩ thấy */
export interface IntakeFact {
  factType: string;
  templateLabel: string;
  detail: string;
  siteText: string;
  onsetText: string;
}

export interface Appointment {
  id: string;
  patientProfileId: string;
  doctorId: string | null;
  doctorName: string | null;
  scheduledAt: string;
  status: AppointmentStatus;
  reason: string;
  cancelReason: string | null;
  createdAt: string;
  encounterId: string | null;
  /** giờ lễ tân check-in: thứ tự khám trong ca */
  checkedInAt: string | null;
}





export interface ImagePrediction {
  fileId: string;
  url: string | null;
  fileName: string;
  topK: { label: string; labelName: string; score: number }[];
}


export interface DoctorAppointment extends Appointment {
  patient: PatientProfile;
}

export interface DoctorAppointmentDetail extends DoctorAppointment {
  facts: ClinicalFact[];
  intakeFacts: IntakeFact[];
  intakeDisclaimer: string;
  longTermFacts: ClinicalFact[];
}

export interface DiagnosisOption {
  code: string;
  label: string;
}

export interface EncounterDraft extends FinalizeDraft {
  encounterId: string;
  appointmentId: string;
  images: ImagePrediction[];
  diagnosisOptions: DiagnosisOption[];
}

// nháp các trường nhập ở form khám, lưu ở dòng nháp của bảng kết luận theo lần khám
export interface ConclusionDraft {
  value: import("@/features/doctor").FinalizeInput;
  diagnosisCode: string;
}

export interface ExamReportOutput {
  conclusion: ConclusionDraft | null;
  generated: import("@/features/diagnosis").ExamReportDraft | null;
  instructions: string;
  stale: boolean;
  selectedDisease: string | null;
  prediction: import("@/features/diagnosis").DiagnosisResult | null;
}

export interface ExamDraft {
  reportOutput: ExamReportOutput | null;
  examInput: import("@/features/diagnosis").DiagnosisInput | null;
  updatedAt: string | null;
}
