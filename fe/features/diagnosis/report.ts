import { splitReportCitations } from "./reportCitations";
import type { ReportSourceLinks } from "@/features/doctor";
import { newReportSections, serializeReportSections } from "@/features/doctor";
import type { DiagnosisInput, ExamReportDraft, GeneratedDiagnosisReport } from "./types";
import { describeTestParameters } from "./constants";

// Các mục 1–6 lấy từ thông tin tiếp nhận và dữ kiện khám, không phụ thuộc kết quả AI.
export function deriveExamSections(input: DiagnosisInput, summary: Record<string, string[]>, label: (id: string) => string, patientName?: string) {
  const h = input.history;
  const history = [h.surgery, h.habits, h.family, ...h.diseases.map(label),
    ...h.drugs.filter((d) => d.name).map((d) => [label(d.name), d.duration].filter(Boolean).join(" · ")),
    ...h.allergies.map((id) => `Dị ứng: ${label(id)}`), ...h.exposures.map(label), ...input.patient.states,
    h.contact === "yes" ? `Người xung quanh bị tương tự${h.contactWho ? `: ${h.contactWho}` : ""}` : h.contact === "no" ? "Không có người xung quanh bị tương tự" : ""];
  const tests = input.tests.filter((test) => test.name).map((test) =>
    [label(test.name), test.specimen, test.site && label(test.site), test.date, test.result,
      ...describeTestParameters(test), test.description, ...(test.findings ?? []).map(label)].filter(Boolean).join(" · "));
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
  const raw = generated.record;
  const r = { ...raw };
  const sourceLinks: ReportSourceLinks = {};
  const fields = {
    summary: "summary", reasoning: "reasoning", definitive_diagnosis: "diagnosis", stage_diagnosis: "stage",
    complication_diagnosis: "complications", differential_diagnosis: "differential", suggested_tests: "suggestedTests",
    local_treatment: "localTreatment", systemic_treatment: "systemicTreatment", surgical_treatment: "surgicalTreatment",
    follow_up: "followUp", prognosis: "prognosis", prevention: "prevention",
  } as const;
  for (const key of Object.keys(fields) as (keyof typeof fields)[]) {
    const value = raw[key];
    const split = splitReportCitations(Array.isArray(value) ? value.join("\n") : value);
    const links = split.ids.flatMap((id) => {
      const source = generated.sources.find((item) => item.id === id);
      if (!source) return [];
      return [{ label: id, citation: source.document_id ? { documentId: source.document_id, chunkId: source.chunk_id,
        pageStart: source.page_start, pageEnd: source.page_end } : null }];
    });
    if (links.length) sourceLinks[fields[key]] = links;
    if (key === "suggested_tests" || key === "differential_diagnosis") {
      r[key] = (value as string[]).map((item) => splitReportCitations(item).text);
    } else {
      r[key] = split.text;
    }
  }
  const reportSections = {
    ...newReportSections(),
    ...deriveExamSections(input, summary, label, patientName),
    suggestedTests: r.suggested_tests.map((item) => `- ${item}`).join("\n"),
    summary: r.summary, stage: r.stage_diagnosis, complications: r.complication_diagnosis,
    differential: r.differential_diagnosis.map((item) => `- ${item}`).join("\n"),
    localTreatment: r.local_treatment, systemicTreatment: r.systemic_treatment, surgicalTreatment: r.surgical_treatment,
    followUp: r.follow_up, prognosis: r.prognosis, prevention: r.prevention,
    references: "",
    disclaimer: generated.disclaimer,
  };
  return {
    diagnosis: generated.diagnosis, reasoning: r.reasoning, reportSections, sourceLinks,
    ...serializeReportSections(reportSections, generated.diagnosis, r.reasoning),
  };
}
