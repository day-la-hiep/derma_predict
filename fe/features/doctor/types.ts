/** Types cho khu bác sĩ: báo cáo kết luận, dữ kiện lâm sàng, hồ sơ bệnh nhân, đồ thị hành trình. */

/* ────────── Patient Profile ────────── */

export type ProfileRelationship = "self" | "child" | "parent" | "spouse" | "other";

export interface PatientProfile {
  id: string;
  fullName: string;
  dob: string;
  gender: "male" | "female";
  relationship: ProfileRelationship;
  phone: string | null;
  allergies: string;
  medicalHistory: string;
}

/* ────────── Final Report (báo cáo kết luận) ────────── */

export type Urgency = "emergency" | "few_days" | "monitor";
export type FactOrigin = "patient_reported" | "ai_inferred" | "doctor_observed" | "doctor_corrected";

export interface SnapshotFile {
  fileName: string;
  contentType: string | null;
  url: string | null;
}

export interface SnapshotMessage {
  id: string;
  sender: "patient" | "ai" | "doctor";
  content: string;
  createdAt: string | null;
  files: SnapshotFile[];
}

export interface SnapshotFact {
  factType: ClinicalFactType;
  label: string;
  detail: string;
  origin: FactOrigin;
  sources: SnapshotMessage[];
  /** vị trí, khởi phát và có/không (graph theo dõi); snapshot cũ không có */
  siteText?: string | null;
  onsetText?: string | null;
  present?: boolean;
}

/** Bản chụp bất biến của phiếu bác sĩ đã chốt (cột `final_reports.snapshot`) */
export interface FinalReportSnapshot {
  patientProfile: Omit<PatientProfile, "id">;
  assessment: { reasoning: string; urgency: Urgency; instructions: string[]; /** mô tả của bác sĩ lúc khám; báo cáo cũ không có */ description?: string };
  clinicalFacts: SnapshotFact[];
}

export interface FinalReportImage {
  id: string;
  file: { fileName: string; contentType: string | null; storageKey: string; url: string | null };
  bodySite: string;
  description: string;
  confirmedLabel: string | null;
  capturedAt: string | null;
}

export interface FinalReport {
  id: string;
  diagnosis: string;
  notes: string;
  isReferenceCase: boolean;
  doctorName: string | null;
  createdAt: string;
  consultationSessionId: string | null;
  conversationId: string | null;
  /** lần khám tạo ra báo cáo; null với báo cáo cũ chốt theo phiên tư vấn */
  encounterId: string | null;
  /** null với báo cáo kết luận ghi trước khi có snapshot */
  snapshot: FinalReportSnapshot | null;
  images: FinalReportImage[];
}

/** Một dòng ở màn Lịch sử khám: báo cáo kết luận kèm hồ sơ bệnh nhân */
export interface FinalReportItem extends FinalReport {
  patient: PatientProfile;
}

/** Một dòng dữ kiện trong form chốt */
export interface FactDraft {
  /** bác sĩ đã bỏ dữ kiện AI này; không gửi lên khi chốt (có thể khôi phục trước khi lưu) */
  removed?: boolean;
  key: string;
  /** fact trích từ hội thoại mà dòng này dựa vào; null = bác sĩ tự ghi */
  sourceFactId: string | null;
  factType: ClinicalFactType;
  label: string;
  detail: string;
  /** chỉ để hiển thị: lấy từ graph theo dõi của dữ kiện nguồn, server tự giữ khi chốt */
  siteText?: string | null;
  onsetText?: string | null;
  present?: boolean;
  /** giá trị gốc để biết bác sĩ đã sửa hay chưa (tính origin hiển thị) */
  original: { label: string; detail: string; factType: ClinicalFactType; origin: FactOrigin } | null;
  sources: SnapshotMessage[];
}

/** Gợi ý tổng hợp từ graph bệnh nhân và graph da liễu; chỉ tham khảo, không phải chẩn đoán */

export interface FinalizeDraft {
  patient: PatientProfile;
  facts: FactDraft[];
}

/** Các mục của form kết luận; chỉ ở frontend, được ghép vào notes/description/instructions khi lưu. */
export interface ReportSections {
  administration: string; chiefComplaint: string; course: string; history: string; examination: string;
  performedTests: string; suggestedTests: string; summary: string; stage: string; complications: string; differential: string;
  localTreatment: string; systemicTreatment: string; surgicalTreatment: string; followUp: string; prognosis: string; prevention: string;
  references: string; disclaimer: string;
}

export type ReportSourceLinks = Partial<Record<keyof ReportSections | "reasoning" | "diagnosis", {
  label: string;
  citation: import("@/features/citation").CitationRef | null;
}[]>>;

export interface FinalizeInput {
  reportSections?: ReportSections;
  diagnosis: string;
  notes: string;
  isReferenceCase: boolean;
  reasoning: string;
  /** mô tả của bác sĩ về lần khám; hệ thống đọc và chuyển thành dữ kiện đã xác nhận khi chốt */
  description: string;
  urgency: Urgency;
  instructions: string[];
  facts: FactDraft[];
  images: { fileId: string; bodySite: string; description: string; confirmedLabel: string | null }[];
}

/* ────────── Clinical Facts ────────── */

export type ClinicalFactType =
  | "symptom"
  | "lesion"
  | "history"
  | "medication"
  | "allergy"
  | "image_finding"
  | "other";

export interface ClinicalFact {
  id: string;
  templateLabel: string;
  factType: ClinicalFactType;
  detail: string;
  /** false = người bệnh nói không có ("không ngứa") */
  present?: boolean;
  /** vị trí (tổn thương) và khởi phát lấy từ graph theo dõi */
  siteText?: string | null;
  onsetText?: string | null;
  onsetAt?: string | null;
  /** bác sĩ xác nhận lúc chốt; null = AI ghi, chưa kiểm chứng */
  verifiedAt: string | null;
  createdAt: string;
  updatedAt: string | null;
  sourceMessageIds?: string[];
  sourceMessages?: SnapshotMessage[];
  /** image = chỉ model ảnh nhìn thấy, người bệnh chưa kể */
  origin?: "text" | "image";
}

/* ────────── Chat Message (read-only cho bác sĩ) ────────── */

export interface DoctorViewMessage {
  id: string;
  conversationId?: string;
  sender: "patient" | "ai" | "doctor";
  content: string;
  messageType: string;
  createdAt: string;
  attachments?: { id: string; name: string; url?: string; contentType?: string }[];
}
