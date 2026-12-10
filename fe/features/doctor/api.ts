// adapter nhận payload thô (snake_case từ backend hoặc camelCase từ mock) nên cố ý để `any`
/* eslint-disable @typescript-eslint/no-explicit-any */
import axios from "axios";
import { api } from "@/services/client";
import type {
  ClinicalFactType,
  FinalReportItem,
  FinalizeDraft,
  FinalizeInput,
  FinalReport,
  FinalReportSnapshot,
  PatientProfile,
  ProfileRelationship,
  Urgency,
} from "./types";

/** Trích xuất thông báo lỗi chuẩn từ FastAPI detail */
export function errorMessage(e: unknown): string {
  if (axios.isAxiosError(e)) {
    const detail = e.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail))
      return detail.map((d) => d?.msg ?? String(d)).join("; ");
    if (e.code === "ECONNABORTED") return "Quá thời gian chờ phản hồi từ máy chủ.";
    if (!e.response) return "Không thể kết nối đến máy chủ Core API.";
    return `Lỗi HTTP ${e.response.status}`;
  }
  return e instanceof Error ? e.message : "Đã có lỗi không xác định xảy ra.";
}

/** Backend FastAPI bọc mọi kết quả trong `{ data: T }` (`ApiResponse[T]`) */
async function unwrap<T>(p: Promise<{ data: { data?: T } } | { data: T }>): Promise<T> {
  const res = (await p).data;
  if (res && typeof res === "object" && "data" in res) {
    return (res as { data: T }).data;
  }
  return res as T;
}

const USE_MOCK = process.env.NEXT_PUBLIC_USE_MOCK === "true";

export function adaptPatient(raw: any): PatientProfile {
  return {
    id: raw?.id ?? "",
    fullName: raw?.fullName ?? raw?.full_name ?? "Bệnh nhân",
    dob: raw?.dob ?? "1995-01-01",
    gender: raw?.gender === "female" ? "female" : "male",
    relationship: (raw?.relationship ?? "self") as ProfileRelationship,
    phone: raw?.phone ?? null,
    allergies: raw?.allergies ?? "",
    medicalHistory: raw?.medicalHistory ?? raw?.medical_history ?? "",
  };
}

function adaptSnapshot(raw: any): FinalReportSnapshot | null {
  if (!raw) return null;
  const p = adaptPatient(raw.patient_profile);
  return {
    patientProfile: {
      fullName: p.fullName,
      dob: p.dob,
      gender: p.gender,
      relationship: p.relationship,
      phone: p.phone,
      allergies: p.allergies,
      medicalHistory: p.medicalHistory,
    },
    assessment: {
      reasoning: raw.assessment?.reasoning ?? "",
      urgency: (raw.assessment?.urgency ?? "monitor") as Urgency,
      instructions: raw.assessment?.instructions ?? [],
      description: raw.assessment?.description ?? "",
    },
  };
}

export function adaptFinalReport(raw: any): FinalReport {
  return {
    id: raw.id ?? "",
    diagnosis: raw.diagnosis ?? "",
    notes: raw.notes ?? "",
    isReferenceCase: Boolean(raw.isReferenceCase ?? raw.is_reference_case),
    doctorName: raw.doctorName ?? raw.doctor_name ?? null,
    createdAt: raw.createdAt ?? raw.created_at ?? new Date().toISOString(),
    consultationSessionId: raw.consultation_session_id ?? null,
    conversationId: raw.conversation_id ?? null,
    encounterId: raw.encounter_id ?? null,
    snapshot: adaptSnapshot(raw.snapshot),
  images: (raw.images ?? []).map((img: any) => ({
    id: img.id ?? "",
    file: {
      fileName: img.file?.file_name ?? img.file?.fileName ?? "",
      contentType: img.file?.content_type ?? img.file?.contentType ?? null,
      storageKey: img.file?.storage_key ?? img.file?.storageKey ?? "",
      url: img.file?.url ?? null,
    },
    bodySite: img.body_site ?? img.bodySite ?? "",
    description: img.description ?? "",
    confirmedLabel: img.confirmed_label ?? img.confirmedLabel ?? null,
    capturedAt: img.captured_at ?? img.capturedAt ?? null,
  })),
  };
}

function adaptFinalReportItem(raw: any): FinalReportItem {
  return { ...adaptFinalReport(raw), patient: adaptPatient(raw.patient) };
}

export function adaptDraft(raw: any): FinalizeDraft {
  return {
    patient: adaptPatient(raw.patient),
    facts: (raw.facts ?? []).map((f: any) => {
      const factType = (f.fact_type ?? "other") as ClinicalFactType;
      return {
        key: f.source_fact_id,
        sourceFactId: f.source_fact_id,
        factType,
        label: f.label ?? "",
        detail: f.detail ?? "",
      };
    }),
  };
}

export function toFinalizeBody(body: FinalizeInput) {
  return {
    diagnosis: body.diagnosis.trim(),
    notes: body.notes.trim(),
    is_reference_case: body.isReferenceCase,
    reasoning: body.reasoning.trim(),
    description: body.description.trim(),
    urgency: body.urgency,
    instructions: body.instructions.map((i) => i.trim()).filter(Boolean),
    facts: body.facts
      .filter((f) => !f.removed && f.label.trim())
      .map((f) => ({
        source_fact_id: f.sourceFactId,
        fact_type: f.factType,
        label: f.label.trim(),
        detail: f.detail.trim(),
      })),
    // các mục phiếu kết luận lưu thành cột riêng ở encounter service
    report_sections: body.reportSections && {
      summary: body.reportSections.summary,
      stage: body.reportSections.stage,
      complications: body.reportSections.complications,
      differential: body.reportSections.differential,
      suggested_tests: body.reportSections.suggestedTests,
      local_treatment: body.reportSections.localTreatment,
      systemic_treatment: body.reportSections.systemicTreatment,
      surgical_treatment: body.reportSections.surgicalTreatment,
      follow_up: body.reportSections.followUp,
      prognosis: body.reportSections.prognosis,
      prevention: body.reportSections.prevention,
    },
  };
}

export const doctorApi = {
  /** Lịch sử khám: báo cáo kết luận do chính bác sĩ đang đăng nhập chốt */
  async listMyFinalReports(q: string): Promise<FinalReportItem[]> {
    if (USE_MOCK) return [];
    const raw = await unwrap<any[]>(api.get("/doctor/final-reports", { params: q ? { q } : undefined }));
    return Array.isArray(raw) ? raw.map(adaptFinalReportItem) : [];
  },

  /** Toàn bộ lịch sử khám của một bệnh nhân (mọi bác sĩ) */
  async listProfileFinalReports(profileId: string): Promise<FinalReport[]> {
    if (USE_MOCK) return [];
    const raw = await unwrap<any[]>(
      api.get(`/doctor/patient-profiles/${encodeURIComponent(profileId)}/final-reports`)
    );
    return Array.isArray(raw) ? raw.map(adaptFinalReport) : [];
  },

  /** Lấy đồ thị hành trình bệnh nhân (Personal Knowledge Graph qua các phiên) */

};
