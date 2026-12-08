import type { FinalizeInput, PatientProfile, ReportSections } from "./types";

export function newReportSections(patient?: PatientProfile, reason = ""): ReportSections {
  return {
    administration: patient ? [patient.fullName, patient.dob && `Ngày sinh: ${patient.dob}`,
      patient.gender === "female" ? "Nữ" : "Nam", patient.phone].filter(Boolean).join(" · ") : "",
    chiefComplaint: reason, course: "",
    history: patient ? [patient.medicalHistory, patient.allergies && `Dị ứng: ${patient.allergies}`].filter(Boolean).join("\n") : "",
    examination: "", performedTests: "", suggestedTests: "", summary: "", stage: "", complications: "", differential: "",
    localTreatment: "", systemicTreatment: "", surgicalTreatment: "", followUp: "", prognosis: "", prevention: "",
    references: "", disclaimer: "Kết quả AI là gợi ý hỗ trợ, không phải chẩn đoán y khoa. Bác sĩ chịu trách nhiệm kết luận.",
  };
}

// Chỉ một nguồn chỉnh sửa; các trường wire được ghép lại từ đúng nội dung bác sĩ đang xem.
export function serializeReportSections(s: ReportSections, diagnosis: string, reasoning: string): Pick<FinalizeInput, "description" | "notes" | "instructions"> {
  const section = (title: string, lines: string[]) => `${title}\n${lines.filter((line) => line.trim()).join("\n") || "Chưa ghi nhận"}`;
  const observed = [
    section("2. Lý do đến khám", [s.chiefComplaint]),
    section("3. Quá trình bệnh lý", [s.course]),
    section("4. Tiền sử", [s.history]),
    section("5. Thăm khám hiện tại", [s.examination]),
  ];
  const treatments = [s.localTreatment && `Tại chỗ: ${s.localTreatment}`,
    s.systemicTreatment && `Toàn thân: ${s.systemicTreatment}`, s.surgicalTreatment && `Can thiệp: ${s.surgicalTreatment}`];
  return {
    description: [...observed, section("Cận lâm sàng đã có", [s.performedTests])].join("\n\n"),
    notes: [section("1. Hành chính", [s.administration]), ...observed,
      section("6. Cận lâm sàng", [s.performedTests, s.suggestedTests && `Đề nghị:\n${s.suggestedTests}`]),
      section("7. Tóm tắt – biện luận – chẩn đoán", [s.summary, reasoning, diagnosis,
        s.stage && `Giai đoạn: ${s.stage}`, s.complications && `Biến chứng: ${s.complications}`,
        s.differential && `Phân biệt:\n${s.differential}`]),
      section("8. Điều trị", [...treatments, s.followUp && `Theo dõi: ${s.followUp}`]),
      section("9. Tiên lượng", [s.prognosis]), section("10. Phòng bệnh", [s.prevention]),
      s.references && section("Tài liệu tham khảo", [s.references]), s.disclaimer,
    ].filter(Boolean).join("\n\n"),
    instructions: [...treatments, s.followUp && `Theo dõi: ${s.followUp}`, s.prevention && `Phòng bệnh: ${s.prevention}`].filter((line) => line.trim()),
  };
}
