import type { ReactNode } from "react";
import { DISCLAIMER } from "../constants";
import { CitationButton } from "@/features/citation";
import { CitedText, toCitation } from "./CitedText";
import type { DiagnosisInput, Lesion, DiagnosisSource, MedicalRecord as Record_, Tri } from "../types";

type Label = (id: string) => string;

const join = (items: (string | false | undefined)[]) => items.filter(Boolean).join(", ");
const triText = (label: string, v: Tri) => (v === "yes" ? label : v === "no" ? `Không ${label.toLowerCase()}` : "");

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

// dòng trống thì ghi "Chưa ghi nhận" để bác sĩ thấy mục nào của khung bệnh án còn thiếu
// `sources` chỉ truyền cho dòng LLM viết: nhãn [E1] trong đó bấm được để mở nguồn
function Row({ label, value, sources }: { label: string; value: string | string[]; sources?: DiagnosisSource[] }) {
  const text = Array.isArray(value) ? value.filter(Boolean).join("; ") : value;
  return (
    <p className="text-xs leading-relaxed">
      <span className="font-medium text-muted-foreground">{label}: </span>
      <span className={text ? "text-foreground" : "italic text-muted-foreground"}>
        {!text ? "Chưa ghi nhận" : sources ? <CitedText text={text} sources={sources} /> : text}
      </span>
    </p>
  );
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-sm font-semibold text-foreground">{title}</h3>
      {children}
    </section>
  );
}

// Khung bệnh án da liễu theo giáo trình (mục 3.1–3.10): 3.1–3.5 lấy từ form, 3.6 (đề nghị)–3.10 do LLM viết từ tài liệu
export function MedicalRecord({ input, record, sources, label, patientName }: { input: DiagnosisInput; record: Record_; sources: DiagnosisSource[]; label: Label; patientName?: string }) {
  const { patient: p, history: h, symptoms: s, general: g } = input;
  return (
    <section className="flex flex-col gap-4 rounded-xl border border-border bg-card p-5">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="font-serif text-lg font-semibold text-foreground">Bệnh án da liễu</h2>
        <span className="text-[11px] text-muted-foreground">Bản nháp gợi ý, bác sĩ rà soát trước khi dùng</span>
      </div>

      <Part title="1. Hành chính">
        {patientName && <Row label="Họ tên" value={patientName} />}
        <Row label="Tuổi" value={p.age && `${p.age} ${p.ageUnit}`} />
        <Row label="Giới" value={p.sex} />
        <Row label="Nghề nghiệp" value={p.occupation} />
        <Row label="Nơi sống" value={p.region} />
        <Row label="Ngày khám" value={new Date().toLocaleDateString("vi-VN")} />
        {!patientName && <p className="text-[11px] text-muted-foreground">Họ tên, địa chỉ không nhập ở chức năng này để giữ dữ liệu ẩn danh.</p>}
      </Part>

      <Part title="2. Lý do đến khám">
        <Row label="Lý do" value={h.chiefComplaint} />
      </Part>

      <Part title="3. Quá trình bệnh lý">
        <Row label="Diễn biến" value={join([h.courseDescription, s.duration && `${s.duration} ${s.durationUnit}`, s.course])} />
        <Row label="Thuốc đã dùng" value={h.drugs.filter((d) => d.name).map((d) => join([label(d.name), d.duration]))} />
        <Row label="Điều trị, kết quả" value={join([h.treatments, h.response])} />
      </Part>

      <Part title="4. Tiền sử">
        <Row label="Ngoại khoa" value={h.surgery} />
        <Row label="Nội khoa" value={h.diseases.map(label)} />
        <Row label="Dị ứng" value={h.allergies.map(label)} />
        <Row label="Cơ địa, trạng thái sinh lý" value={p.states} />
        <Row label="Thói quen, tiếp xúc" value={[h.habits, ...h.exposures.map(label)]} />
        <Row label="Gia đình" value={join([h.family, triText("Người xung quanh bị tương tự", h.contact), h.contactWho])} />
      </Part>

      <Part title="5. Thăm khám hiện tại">
        <Row label="Toàn thân" value={join([
          g.pulse && `mạch ${g.pulse} lần/phút`, g.temperature && `nhiệt độ ${g.temperature} °C`,
          g.systolic && `huyết áp ${g.systolic}/${g.diastolic || "?"} mmHg`, g.respiratoryRate && `nhịp thở ${g.respiratoryRate} lần/phút`,
          g.weight && `cân nặng ${g.weight} kg`, ...s.systemic.map(label),
        ])} />
        <Row label="Da – niêm mạc, cơ năng" value={join([
          ...Object.entries(s.items).map(([id, it]) => (it.state === "yes" && it.severity ? `${label(id)} ${it.severity.toLowerCase()}` : triText(label(id), it.state))),
          s.other,
        ])} />
        <Row label="Da – niêm mạc, thực thể" value={[...input.lesions.map((l) => summarizeLesion(l, label)), input.extent.bsa && `diện tích da ${input.extent.bsa}%`]} />
        <Row label="Nghiệm pháp" value={input.signs.filter((r) => r.name).map((r) => join([label(r.name), r.result.toLowerCase(), r.method, r.site && `tại ${label(r.site)}`]))} />
        <Row label="Các cơ quan khác (thần kinh)" value={[
          ...input.nerves.filter((n) => n.nerve).map((n) => join([`${label(n.nerve)} ${n.side}`, triText("To", n.enlarged), triText("Đau", n.tender)])),
          ...input.motorSensory.filter((m) => m.site).map((m) => join([`Vận động/cảm giác ${label(m.site)}`, m.result.toLowerCase()])),
        ]} />
      </Part>

      <Part title="6. Cận lâm sàng">
        <Row label="Đã có" value={input.tests.filter((t) => t.name).map((t) =>
          join([label(t.name), t.result.toLowerCase(), t.value && `${t.value}${t.unit ? ` ${t.unit}` : ""}`, ...(t.findings ?? []).map(label), t.description]))} />
        <Row label="Đề nghị làm thêm" value={record.suggested_tests} sources={sources} />
      </Part>

      <Part title="7. Tóm tắt – biện luận – chẩn đoán">
        <Row label="Tóm tắt" value={record.summary} sources={sources} />
        <Row label="Biện luận" value={record.reasoning} sources={sources} />
        <Row label="Chẩn đoán xác định" value={record.definitive_diagnosis} sources={sources} />
        <Row label="Chẩn đoán giai đoạn" value={record.stage_diagnosis} sources={sources} />
        <Row label="Chẩn đoán biến chứng" value={record.complication_diagnosis} sources={sources} />
        <Row label="Chẩn đoán phân biệt" value={record.differential_diagnosis} sources={sources} />
      </Part>

      <Part title="8. Điều trị (hướng chung theo tài liệu)">
        <Row label="Tại chỗ" value={record.local_treatment} sources={sources} />
        <Row label="Toàn thân" value={record.systemic_treatment} sources={sources} />
        <Row label="Ngoại khoa" value={record.surgical_treatment} sources={sources} />
        <Row label="Theo dõi" value={record.follow_up} sources={sources} />
      </Part>

      <Part title="9. Tiên lượng">
        <Row label="Tiên lượng" value={record.prognosis} sources={sources} />
      </Part>

      <Part title="10. Phòng bệnh">
        <Row label="Phòng bệnh" value={record.prevention} sources={sources} />
      </Part>

      {sources.length > 0 && (
        <Part title="Tài liệu tham khảo">
          {sources.map((source) => (
            <details key={source.id} className="text-xs leading-relaxed">
              <summary className="cursor-pointer text-foreground">
                <span className="font-mono text-muted-foreground">[{source.id}]</span>{" "}
                <CitationButton label={[source.title, source.section, source.pages].filter(Boolean).join(" · ")} citation={toCitation(source)} />
              </summary>
              <blockquote className="mt-1 border-l-2 border-border pl-2 text-muted-foreground">{source.text}</blockquote>
            </details>
          ))}
        </Part>
      )}

      <p className="border-t border-border pt-3 text-[11px] leading-relaxed text-muted-foreground">{DISCLAIMER} Mục điều trị không phải đơn thuốc.</p>
    </section>
  );
}
