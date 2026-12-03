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
  /** null khi đặt lịch không qua chat; có đợt sau khi bác sĩ gắn hoặc bắt đầu khám */
  episodeId: string | null;
  bodySite: string | null;
  bodySiteLabel: string | null;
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

/** Đợt bệnh nhìn từ bệnh nhân: không có giả thuyết AI */
export interface PatientEpisode {
  id: string;
  bodySite: string;
  bodySiteLabel: string;
  status: string;
  updatedAt: string;
  facts: string[];
  bookable: boolean;
  notBookableReason: string | null;
  appointment: Appointment | null;
}

/** Tham chiếu để mở đúng đoạn sách đã dẫn; ca cũ không có */
export interface EvidenceRef {
  documentId: string;
  chunkId: string | null;
  pageStart: number | null;
  pageEnd: number | null;
}

export interface Evidence {
  source: string;
  text: string;
  ref: EvidenceRef | null;
}

export interface Hypothesis {
  rank: number;
  diagnosisCode: string;
  diagnosisLabel: string;
  disease: string;
  confidence: string;
  evidence: Evidence[];
  missing: string[];
}

export interface ImagePrediction {
  fileId: string;
  url: string | null;
  fileName: string;
  topK: { label: string; labelName: string; score: number }[];
}

export interface DoctorEpisode {
  id: string;
  bodySite: string;
  bodySiteLabel: string;
  status: string;
  summary: string;
  urgency: string | null;
  redFlags: string[];
  hypotheses: Hypothesis[];
  hypothesesLocked: boolean;
  facts: ClinicalFact[];
  imagePredictions: ImagePrediction[];
  updatedAt: string;
  disclaimer: string;
}

export interface DoctorAppointment extends Appointment {
  patient: PatientProfile;
  topHypothesis: string | null;
}

export interface DoctorAppointmentDetail extends DoctorAppointment {
  episode: DoctorEpisode | null;
  intakeFacts: IntakeFact[];
  intakeDisclaimer: string;
  longTermFacts: ClinicalFact[];
  otherEpisodes: PatientEpisode[];
}

export interface DiagnosisOption {
  code: string;
  label: string;
}

export interface EncounterDraft extends FinalizeDraft {
  encounterId: string;
  appointmentId: string;
  episode: DoctorEpisode;
  images: ImagePrediction[];
  diagnosisOptions: DiagnosisOption[];
}
