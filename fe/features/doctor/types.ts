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

/** Bản chụp bất biến của phiếu bác sĩ đã chốt (cột `final_reports.snapshot`) */
export interface FinalReportSnapshot {
  patientProfile: Omit<PatientProfile, "id">;
  assessment: { reasoning: string; urgency: Urgency; instructions: string[]; /** mô tả của bác sĩ lúc khám; báo cáo cũ không có */ description?: string };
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
  /** dữ kiện lâu dài trong hồ sơ mà dòng này dựa vào; null = bác sĩ tự ghi */
  sourceFactId: string | null;
  factType: ClinicalFactType;
  label: string;
  detail: string;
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
  /** mô tả của bác sĩ về lần khám, lưu vào snapshot phiếu */
  description: string;
  urgency: Urgency;
  instructions: string[];
  facts: FactDraft[];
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

/** Dị ứng, tiền sử, thuốc đang dùng do bệnh nhân khai ở hồ sơ */
export interface LongTermFact {
  id: string;
  templateLabel: string;
  factType: ClinicalFactType;
  detail: string;
  verifiedAt: string | null;
}
