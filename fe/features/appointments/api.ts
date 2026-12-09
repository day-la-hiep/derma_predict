import { adaptDraft, adaptFinalReport, adaptPatient, errorMessage, toFinalizeBody } from "@/features/doctor";
import type { ClinicalFact, FinalizeInput, FinalReport } from "@/features/doctor";
import { api } from "@/services/client";
import type { DiagnosisInput } from "@/features/diagnosis";
import type {
  Appointment,
  Doctor,
  Slot,
  DoctorAppointment,
  DoctorAppointmentDetail,
  EncounterDraft,
  ExamDraft,
  ExamReportOutput,
  ImagePrediction,
} from "./types";

export { errorMessage };

/* eslint-disable @typescript-eslint/no-explicit-any */

async function unwrap<T>(p: Promise<{ data: any }>): Promise<T> {
  const res = (await p).data;
  return (res && typeof res === "object" && "data" in res ? res.data : res) as T;
}

function adaptAppointment(r: any): Appointment {
  return {
    id: r.id,
    patientProfileId: r.patient_profile_id,
    doctorId: r.doctor_id ?? null,
    doctorName: r.doctor_name ?? null,
    scheduledAt: r.scheduled_at,
    status: r.status,
    reason: r.reason ?? "",
    cancelReason: r.cancel_reason ?? null,
    createdAt: r.created_at,
    encounterId: r.encounter_id ?? null,
    checkedInAt: r.checked_in_at ?? null,
  };
}

function adaptFact(f: any): ClinicalFact {
  return {
    id: f.id,
    templateLabel: f.template_label,
    factType: f.fact_type,
    detail: f.detail ?? "",
    present: f.present ?? true,
    siteText: f.site_text ?? null,
    onsetText: f.onset_text ?? null,
    onsetAt: f.onset_at ?? null,
    origin: f.origin === "image" ? "image" : "text",
    verifiedAt: f.verified_at ?? null,
    createdAt: f.created_at,
    updatedAt: f.updated_at ?? null,
  };
}

function adaptImages(list: any[] | undefined): ImagePrediction[] {
  return (list ?? []).map((p) => ({
    fileId: p.file_id,
    url: p.file?.url ?? null,
    fileName: p.file?.file_name ?? "",
    topK: (p.top_k ?? []).map((t: any) => ({ label: t.label, labelName: t.label_name, score: t.score })),
  }));
}

function adaptDoctorItem(r: any): DoctorAppointment {
  return { ...adaptAppointment(r), patient: adaptPatient(r.patient) };
}

function adaptDetail(r: any): DoctorAppointmentDetail {
  return {
    ...adaptDoctorItem(r),
    facts: (r.facts ?? []).map(adaptFact),
    intakeFacts: (r.intake_facts ?? []).map((f: any) => ({
      factType: f.fact_type,
      templateLabel: f.template_label,
      detail: f.detail ?? "",
      siteText: f.site_text ?? "",
      onsetText: f.onset_text ?? "",
    })),
    intakeDisclaimer: r.intake_disclaimer ?? "",
    longTermFacts: (r.long_term_facts ?? []).map(adaptFact),
  };
}

const enc = encodeURIComponent;

export const appointmentApi = {
  async listDoctors(): Promise<Doctor[]> {
    return (await unwrap<any[]>(api.get("/doctors"))).map((d) => ({ id: d.id, fullName: d.full_name, description: d.description ?? "" }));
  },
  /** `date`: YYYY-MM-DD theo giờ Việt Nam */
  async listSlots(date: string): Promise<Slot[]> {
    const list = await unwrap<any[]>(api.get("/appointments/slots", { params: { date } }));
    return list.map((s) => ({ start: s.start, end: s.end, label: s.label, past: s.past, fullDoctorIds: s.full_doctor_ids ?? [] }));
  },
  async book(body: { profileId: string; doctorId: string; scheduledAt: string; reason: string }): Promise<Appointment> {
    const r = await unwrap<any>(
      api.post("/appointments", {
        patient_profile_id: body.profileId,
        doctor_id: body.doctorId,
        scheduled_at: body.scheduledAt,
        reason: body.reason,
      })
    );
    return adaptAppointment(r);
  },
  async listMine(): Promise<Appointment[]> {
    return (await unwrap<any[]>(api.get("/appointments"))).map(adaptAppointment);
  },
  async cancelMine(id: string, reason: string): Promise<Appointment> {
    return adaptAppointment(await unwrap<any>(api.post(`/appointments/${enc(id)}/cancel`, { reason })));
  },

  async listDoctor(): Promise<DoctorAppointment[]> {
    return (await unwrap<any[]>(api.get("/doctor/appointments"))).map(adaptDoctorItem);
  },
  async detail(id: string): Promise<DoctorAppointmentDetail> {
    return adaptDetail(await unwrap<any>(api.get(`/doctor/appointments/${enc(id)}`)));
  },
  async action(id: string, action: "start" | "revert-start"): Promise<DoctorAppointmentDetail> {
    return adaptDetail(await unwrap<any>(api.post(`/doctor/appointments/${enc(id)}/${action}`)));
  },
  async cancelDoctor(id: string, reason: string): Promise<DoctorAppointmentDetail> {
    return adaptDetail(await unwrap<any>(api.post(`/doctor/appointments/${enc(id)}/cancel`, { reason })));
  },
  async listReception(start: string, end?: string): Promise<DoctorAppointment[]> {
    return (await unwrap<any[]>(api.get("/reception/appointments", { params: { start, end } }))).map(adaptDoctorItem);
  },
  async checkIn(id: string): Promise<DoctorAppointment> {
    return adaptDoctorItem(await unwrap<any>(api.post(`/reception/appointments/${enc(id)}/check-in`)));
  },
  async encounterDraft(encounterId: string): Promise<EncounterDraft> {
    const r = await unwrap<any>(api.get(`/doctor/encounters/${enc(encounterId)}/finalize-draft`));
    return {
      ...adaptDraft(r),
      encounterId: r.encounter_id,
      appointmentId: r.appointment_id,
      images: adaptImages(r.images),
      diagnosisOptions: r.diagnosis_options ?? [],
    };
  },
  async examDraft(encounterId: string): Promise<ExamDraft> {
    const r = await unwrap<any>(api.get(`/doctor/encounters/${enc(encounterId)}/exam-draft`));
    return { examInput: r.exam_input ?? null, reportOutput: r.report_output ?? null, updatedAt: r.updated_at ?? null };
  },
  async saveExamDraft(encounterId: string, examInput: DiagnosisInput, reportOutput: ExamReportOutput): Promise<ExamDraft> {
    const r = await unwrap<any>(api.put(`/doctor/encounters/${enc(encounterId)}/exam-draft`, { exam_input: examInput, report_output: reportOutput }));
    return { examInput: r.exam_input ?? null, reportOutput: r.report_output ?? null, updatedAt: r.updated_at ?? null };
  },
  async finalizeEncounter(encounterId: string, body: FinalizeInput, diagnosisCode: string): Promise<FinalReport> {
    const r = await unwrap<any>(
      api.post(`/doctor/encounters/${enc(encounterId)}/finalize`, { ...toFinalizeBody(body), diagnosis_code: diagnosisCode })
    );
    return adaptFinalReport(r);
  },
};
