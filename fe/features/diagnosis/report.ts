import { newReportSections, serializeReportSections } from "@/features/doctor";
import type { DiagnosisInput, ExamReportDraft, GeneratedDiagnosisReport } from "./types";

// Các mục 1–6 lấy từ thông tin tiếp nhận và dữ kiện khám, không phụ thuộc kết quả AI.
export function deriveExamSections(input: DiagnosisInput, summary: Record<string, string[]>, label: (id: string) => string, patientName?: string) {
  const h = input.history;
  const history = [h.surgery, h.habits, h.family, ...h.diseases.map(label),
    ...h.drugs.filter((d) => d.name).map((d) => [label(d.name), d.duration].filter(Boolean).join(" · ")),
    ...h.allergies.map((id) => `Dị ứng: ${label(id)}`), ...h.exposures.map(label), ...input.patient.states,
    h.contact === "yes" ? `Người xung quanh bị tương tự${h.contactWho ? `: ${h.contactWho}` : ""}` : h.contact === "no" ? "Không có người xung quanh bị tương tự" : ""];
  const tests = input.tests.filter((test) => test.name).map((test) =>
    [label(test.name), test.specimen, test.site && label(test.site), test.date, test.result,
      [test.value, test.unit].filter(Boolean).join(" "), test.description, ...(test.findings ?? []).map(label)].filter(Boolean).join(" · "));
  return {
    administration: [patientName, ...(summary.patient ?? [])].filter(Boolean).join(" · "),
    chiefComplaint: h.chiefComplaint,
    course: [h.courseDescription, h.treatments, h.response].filter(Boolean).join("\n"),
    history: history.filter(Boolean).join("\n"),
    examination: [...(summary.lesions ?? []), ...(summary.symptoms ?? [])].join("\n"),
    performedTests: tests.join("\n"),
  };
}

export function toExamReport(input: DiagnosisInput, generated: GeneratedDiagnosisReport, summary: Record<string, string[]>, label: (id: string) => string, patientName?: string): ExamReportDraft {
  const r = generated.record;
  const reportSections = {
    ...newReportSections(),
    ...deriveExamSections(input, summary, label, patientName),
    suggestedTests: r.suggested_tests.join("\n"),
    summary: r.summary, stage: r.stage_diagnosis, complications: r.complication_diagnosis,
    differential: r.differential_diagnosis.join("\n"),
    localTreatment: r.local_treatment, systemicTreatment: r.systemic_treatment, surgicalTreatment: r.surgical_treatment,
    followUp: r.follow_up, prognosis: r.prognosis, prevention: r.prevention,
    references: generated.sources.map((source) => `[${source.id}] ${source.title}${source.pages ? ` · trang ${source.pages}` : ""}`).join("\n"),
    disclaimer: generated.disclaimer,
  };
  return {
    diagnosis: generated.diagnosis, reasoning: r.reasoning, reportSections,
    ...serializeReportSections(reportSections, generated.diagnosis, r.reasoning),
  };
}
