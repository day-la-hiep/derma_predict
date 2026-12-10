import { adaptDraft, adaptFinalReport, adaptPatient, errorMessage, toFinalizeBody } from "@/features/doctor";
import type { FinalizeInput, FinalReport, LongTermFact } from "@/features/doctor";
import { api } from "@/services/client";
import type { DiagnosisInput } from "@/features/diagnosis";
import type {
  Appointment,
  Doctor,
  Slot,
  DoctorAppointment,
  DoctorAppointmentDetail,
  EncounterDraft,
  ClinicalNotesDraft,
  ExamReportOutput,
  StoredImage,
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

function adaptFact(f: any): LongTermFact {
  return { id: f.id, templateLabel: f.template_label, factType: f.fact_type, detail: f.detail ?? "", verifiedAt: f.verified_at ?? null };
}

function adaptDoctorItem(r: any): DoctorAppointment {
  return { ...adaptAppointment(r), patient: adaptPatient(r.patient) };
}

function adaptDetail(r: any): DoctorAppointmentDetail {
  return {
    ...adaptDoctorItem(r),
    longTermFacts: (r.long_term_facts ?? []).map(adaptFact),
    images: (r.images ?? []).map((i: any) => ({ id: i.id, fileName: i.file_name ?? "", url: i.url })),
  };
}

function adaptExamImage(i: any): StoredImage {
  return { id: i.id, fileName: i.file_name || i.file?.file_name || "", url: i.file?.url ?? "" };
}

function adaptNotes(r: any): ClinicalNotesDraft {
  return { clinicalNotes: r.clinical_notes ?? null, reportOutput: r.report_output ?? null, updatedAt: r.updated_at ?? null, images: (r.images ?? []).map(adaptExamImage) };
}

function imageForm(file: File): FormData {
  const form = new FormData();
  form.append("file", file);
  return form;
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
      diagnosisOptions: r.diagnosis_options ?? [],
    };
  },
  async clinicalNotes(encounterId: string): Promise<ClinicalNotesDraft> {
    return adaptNotes(await unwrap<any>(api.get(`/doctor/encounters/${enc(encounterId)}/clinical-notes`)));
  },
  async saveClinicalNotes(encounterId: string, clinicalNotes: DiagnosisInput, reportOutput: ExamReportOutput): Promise<ClinicalNotesDraft> {
    return adaptNotes(await unwrap<any>(api.put(`/doctor/encounters/${enc(encounterId)}/clinical-notes`, { clinical_notes: clinicalNotes, report_output: reportOutput })));
  },
  async addExamImage(encounterId: string, file: File): Promise<StoredImage> {
    const r = await unwrap<any>(api.post(`/doctor/encounters/${enc(encounterId)}/images`, imageForm(file), { headers: { "Content-Type": undefined }, timeout: 60000 }));
    return adaptExamImage({ ...r, file_name: file.name });
  },
  async removeExamImage(encounterId: string, imageId: string): Promise<void> {
    await api.delete(`/doctor/encounters/${enc(encounterId)}/images/${enc(imageId)}`);
  },
  async addAppointmentImage(appointmentId: string, file: File): Promise<StoredImage> {
    const r = await unwrap<any>(api.post(`/appointments/${enc(appointmentId)}/images`, imageForm(file), { headers: { "Content-Type": undefined }, timeout: 60000 }));
    return { id: r.id, fileName: r.file_name ?? file.name, url: r.url };
  },
  async finalizeEncounter(encounterId: string, body: FinalizeInput, diagnosisCode: string): Promise<FinalReport> {
    const r = await unwrap<any>(
      api.post(`/doctor/encounters/${enc(encounterId)}/finalize`, { ...toFinalizeBody(body), diagnosis_code: diagnosisCode })
    );
    return adaptFinalReport(r);
  },
};
