import type { DiagnosisInput, Lesion, Tri } from "./types";
import type { StepId } from "./constants";
import { describeTestParameters } from "./constants";

const join = (items: (string | false | undefined)[]) => items.filter(Boolean).join(", ");

const triText = (label: string, v: Tri) => (v === "yes" ? label : v === "no" ? `Không ${label.toLowerCase()}` : "");

type Label = (id: string) => string;

// mỗi bước → danh sách dữ kiện đã nhập, dùng cho cột tóm tắt và số đếm trên thanh bước
export function summarizeDiagnosisInput(input: DiagnosisInput, label: Label): Record<StepId, string[]> {
  const { patient: p, extent: e, symptoms: s, history: h, general: g } = input;
  return {
    patient: [
      p.age && `${p.age} ${p.ageUnit}`,
      p.sex,
      p.occupation,
      p.region,
      ...p.states,
    ].filter(Boolean) as string[],
    lesions: [
      ...input.lesions.map((l) => summarizeLesion(l, label)).filter(Boolean),
      e.bsa && `Diện tích da ${e.bsa}%`,
    ].filter(Boolean) as string[],
    symptoms: [
      ...Object.entries(s.items).map(([id, it]) => (it.state === "yes" && it.severity ? `${label(id)} ${it.severity.toLowerCase()}` : triText(label(id), it.state))),
      s.other,
      g.pulse && `Mạch ${g.pulse}`, g.temperature && `${g.temperature} °C`,
      g.systolic && `HA ${g.systolic}/${g.diastolic || "?"}`, g.respiratoryRate && `Thở ${g.respiratoryRate}`, g.weight && `${g.weight} kg`,
      ...s.systemic.map(label),
      ...input.signs.filter((row) => row.name).map((row) => [label(row.name), row.result.toLowerCase(), row.site && `tại ${label(row.site)}`].filter(Boolean).join(" · ")),
      ...input.nerves.filter((row) => row.nerve).map((row) => [label(row.nerve), row.side, triText("Thần kinh to", row.enlarged), triText("Đau khi sờ", row.tender)].filter(Boolean).join(" · ")),
      ...input.motorSensory.filter((row) => row.site).map((row) => [label(row.site), row.result && `Vận động / cảm giác: ${row.result}`].filter(Boolean).join(" · ")),

    ].filter(Boolean),
    history: [
      h.chiefComplaint, h.courseDescription, h.surgery, h.habits, h.family,
      ...h.diseases.map(label),
      ...h.drugs.filter((d) => d.name).map((d) => label(d.name)),
      h.treatments && `Đã điều trị${h.response ? `: ${h.response.toLowerCase()}` : ""}`,
      ...h.allergies.map((a) => `Dị ứng ${label(a)}`),
      ...h.exposures.map(label),
      triText("Người xung quanh bị tương tự", h.contact),
    ].filter(Boolean),
    tests: input.tests.filter((t) => t.name).map((t) =>
      [label(t.name), t.result.toLowerCase(), ...describeTestParameters(t), ...(t.findings ?? []).map(label)].filter(Boolean).join(" ")),
    notes: input.impression.trim() ? [input.impression.trim()] : [],
  };
}


export function summarizeLesion(l: Lesion, label: Label): string {
  const names = (ids: string[]) => ids.map((id) => label(id).toLowerCase());
  return join([
    ...l.types.map(label),
    l.other,
    ...names(l.colors),
    ...names(l.surfaces),
    ...names(l.palpation ?? []),
    l.depth && `độ sâu: ${l.depth}`,
    l.count && `${l.count} tổn thương`,
    l.length && `dài ${l.length} cm`,
    l.width && `rộng ${l.width} cm`,
    l.diameter && `đường kính ${l.diameter} cm`,
    ...names(l.shape),
    l.borders.length > 0 && `bờ ${names(l.borders).join(", ")}`,
    ...names(l.distribution),
    l.sites.length > 0 && `ở ${l.sites.map((id) => [label(id).toLowerCase(), l.siteNotes?.[id]?.detail, l.siteNotes?.[id]?.laterality.toLowerCase()].filter(Boolean).join(" ")).join(", ")}`,
  ]);
}

