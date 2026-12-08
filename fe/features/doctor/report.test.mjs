import assert from "node:assert/strict";
import test from "node:test";
import { newReportSections, serializeReportSections } from "./report.ts";

test("prefills administrative data and intake without inventing examination findings", () => {
  const sections = newReportSections({ fullName: "Bệnh nhân thử", dob: "2000-01-02", gender: "female", phone: "0900000000",
    medicalHistory: "Tăng huyết áp", allergies: "Penicillin" }, "Đỏ da sau tắm");
  assert.match(sections.administration, /Bệnh nhân thử/);
  assert.equal(sections.chiefComplaint, "Đỏ da sau tắm");
  assert.match(sections.history, /Penicillin/);
  assert.equal(sections.examination, "");
});

test("keeps proposed tests out of observed facts while retaining them in the complete report", () => {
  const sections = { ...newReportSections(), examination: "Mảng đỏ", performedTests: "Soi KOH âm tính", suggestedTests: "Sinh thiết da" };
  const saved = serializeReportSections(sections, "Nhận định A", "Biện luận A");
  assert.match(saved.description, /Soi KOH âm tính/);
  assert.doesNotMatch(saved.description, /Sinh thiết/);
  assert.match(saved.notes, /Đề nghị:\nSinh thiết da/);
  let previous = -1;
  for (let index = 1; index <= 10; index++) {
    const position = saved.notes.indexOf(`${index}. `);
    assert.ok(position > previous);
    previous = position;
  }
});

test("editing treatment, reasoning and diagnosis updates all saved projections without stale text", () => {
  const sections = { ...newReportSections(), localTreatment: "Điều trị cũ", followUp: "Tái khám sau một tuần", prevention: "Dưỡng ẩm" };
  const edited = serializeReportSections({ ...sections, localTreatment: "Điều trị đã chỉnh" }, "Chẩn đoán đã chỉnh", "Biện luận đã chỉnh");
  assert.doesNotMatch(edited.notes, /Điều trị cũ/);
  assert.match(edited.notes, /Chẩn đoán đã chỉnh/);
  assert.match(edited.notes, /Biện luận đã chỉnh/);
  assert.ok(edited.instructions.includes("Tại chỗ: Điều trị đã chỉnh"));
  assert.ok(edited.instructions.includes("Theo dõi: Tái khám sau một tuần"));
});
