import type { DiagnosisInput, ExamReportDraft, GeneratedDiagnosisReport } from "./types";

// Lưu đủ các phần vào báo cáo hiện có, không cần thêm bảng bệnh án.
export function toExamReport(input: DiagnosisInput, generated: GeneratedDiagnosisReport, summary: Record<string, string[]>, label: (id: string) => string, patientName?: string): ExamReportDraft {
  const r = generated.record;
  const h = input.history;
  const history = [h.surgery, h.habits, h.family, ...h.diseases.map(label),
    ...h.drugs.filter((d) => d.name).map((d) => [label(d.name), d.duration].filter(Boolean).join(" · ")),
    ...h.allergies.map((id) => `Dị ứng: ${label(id)}`), ...h.exposures.map(label), ...input.patient.states,
    h.contact === "yes" ? `Người xung quanh bị tương tự${h.contactWho ? `: ${h.contactWho}` : ""}` : h.contact === "no" ? "Không có người xung quanh bị tương tự" : ""];
  const tests = input.tests.filter((test) => test.name).map((test) =>
    [label(test.name), test.specimen, test.site && label(test.site), test.date, test.result,
      [test.value, test.unit].filter(Boolean).join(" "), test.description, ...(test.findings ?? []).map(label)].filter(Boolean).join(" · "));
  const section = (title: string, lines: (string | undefined)[]) => `${title}\n${lines.filter(Boolean).join("\n") || "Chưa ghi nhận"}`;
  const details = [
    section("1. Hành chính", [patientName, ...(summary.patient ?? [])]),
    section("2. Lý do đến khám", [input.history.chiefComplaint]),
    section("3. Quá trình bệnh lý", [input.history.courseDescription, input.history.treatments, input.history.response]),
    section("4. Tiền sử", history),
    section("5. Thăm khám hiện tại", [...(summary.lesions ?? []), ...(summary.symptoms ?? [])]),
    section("6. Cận lâm sàng", [...tests, ...r.suggested_tests.map((s) => `Đề nghị: ${s}`)]),
    section("7. Tóm tắt – biện luận – chẩn đoán", [r.summary, r.reasoning, r.definitive_diagnosis,
      r.stage_diagnosis && `Giai đoạn: ${r.stage_diagnosis}`, r.complication_diagnosis && `Biến chứng: ${r.complication_diagnosis}`,
      ...r.differential_diagnosis.map((s) => `Phân biệt: ${s}`)]),
    section("8. Điều trị", [r.local_treatment && `Tại chỗ: ${r.local_treatment}`, r.systemic_treatment && `Toàn thân: ${r.systemic_treatment}`,
      r.surgical_treatment && `Can thiệp: ${r.surgical_treatment}`, r.follow_up && `Theo dõi: ${r.follow_up}`]),
    section("9. Tiên lượng", [r.prognosis]),
    section("10. Phòng bệnh", [r.prevention]),
    section("Tài liệu tham khảo", generated.sources.map((s) => `[${s.id}] ${s.title}${s.pages ? ` · trang ${s.pages}` : ""}`)),
    generated.disclaimer,
  ];
  return {
    diagnosis: generated.diagnosis,
    reasoning: r.reasoning,
    description: [...details.slice(1, 5), section("Cận lâm sàng đã có", tests)].join("\n\n"),
    notes: details.join("\n\n"),
    instructions: [r.local_treatment, r.systemic_treatment, r.surgical_treatment, r.follow_up, r.prevention].filter(Boolean),
  };
}
