"use client";

import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { OPTIONS, VITALS, newDrug, newLesion, newSign, newTest } from "../constants";
import type { DiagnosisInput, Extent, GeneralExam, History, Lesion, PatientInfo, SignRow, SiteNote, Symptoms, TestRow } from "../types";
import { useVocabulary } from "../vocabulary";
import { ChipMulti, ChipSingle, Field, RowList, SuggestInput, TriState, VocabPicker, VocabTags, patchRow } from "./fields";

const grid2 = "grid gap-4 sm:grid-cols-2";

export function PatientStep({ value, onChange }: { value: PatientInfo; onChange: (v: PatientInfo) => void }) {
  const set = (patch: Partial<PatientInfo>) => onChange({ ...value, ...patch });
  return (
    <div className="flex flex-col gap-5">
      <div className={grid2}>
        <Field label="Tuổi">
          <div className="flex items-center gap-2">
            <Input type="number" min={0} value={value.age} onChange={(e) => set({ age: e.target.value })} className="h-9 w-24 font-mono tabular-nums" aria-label="Tuổi" />
            <ChipSingle options={OPTIONS.ageUnit} value={value.ageUnit} onChange={(v) => set({ ageUnit: v || "năm" })} />
          </div>
        </Field>
        <Field label="Giới">
          <ChipSingle options={OPTIONS.sex} value={value.sex} onChange={(v) => set({ sex: v })} />
        </Field>
        <Field label="Nghề nghiệp">
          <Input value={value.occupation} onChange={(e) => set({ occupation: e.target.value })} placeholder="Nông dân, văn phòng…" className="h-9" />
        </Field>
        <Field label="Nơi sống" hint="Tỉnh/vùng cư trú, dùng để cân nhắc bệnh theo dịch tễ.">
          <Input value={value.region} onChange={(e) => set({ region: e.target.value })} placeholder="Tỉnh, vùng" className="h-9" />
        </Field>
      </div>
      <Field label="Trạng thái sinh lý">
        <ChipMulti options={OPTIONS.states} value={value.states} onChange={(v) => set({ states: v })} />
      </Field>
    </div>
  );
}

// tìm vùng theo tên (kể cả tên vùng cha), hiện cả đường dẫn để phân biệt vùng trùng tên; chọn được vùng ở mọi cấp
function SitePicker({ sites, notes, onChange }: {
  sites: string[]; notes: Record<string, SiteNote>; onChange: (sites: string[], notes: Record<string, SiteNote>) => void;
}) {
  const vocab = useVocabulary();
  const options = vocab.options("sites")
    .filter((option) => !sites.includes(option.value))
    .map((option) => {
      const path = vocab.sitePath(option.value).map(vocab.label);
      return { ...option, label: path.join(" › "), search: `${option.search ?? ""} ${path.join(" ")}` };
    })
    .sort((a, b) => a.label.localeCompare(b.label, "vi"));
  const add = (id: string) => {
    if (id && !sites.includes(id)) onChange([...sites, id], { ...notes, [id]: { laterality: "", detail: "" } });
  };
  const remove = (id: string) => onChange(sites.filter((s) => s !== id), Object.fromEntries(Object.entries(notes).filter(([key]) => key !== id)));
  const setNote = (id: string, patch: Partial<SiteNote>) => onChange(sites, { ...notes, [id]: { ...(notes[id] ?? { laterality: "", detail: "" }), ...patch } });
  return (
    <div className="flex flex-col gap-3">
      <VocabPicker options={options} value="" onChange={add} placeholder="Tìm vị trí: cẳng tay, niêm mạc miệng…" aria-label="Tìm vị trí" chips={<></>} />
      {sites.length > 0 && (
        <ul className="flex flex-col divide-y divide-border rounded-xl border border-border">
          {sites.map((id) => (
            <li key={id} className="flex flex-col gap-2 px-3 py-2">
              <div className="flex items-center gap-2">
                <span className="text-sm text-foreground">{vocab.sitePath(id).map(vocab.label).join(" › ")}</span>
                <Button type="button" variant="ghost" size="sm" className="ml-auto hover:text-destructive" aria-label={`Bỏ ${vocab.label(id)}`} onClick={() => remove(id)}>
                  <Trash2 />
                </Button>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <ChipSingle options={OPTIONS.laterality} value={notes[id]?.laterality ?? ""} onChange={(laterality) => setNote(id, { laterality })} />
                <Input aria-label={`Chi tiết ${vocab.label(id)}`} value={notes[id]?.detail ?? ""} onChange={(e) => setNote(id, { detail: e.target.value })}
                  placeholder="Chi tiết: mu, lòng, mặt duỗi, gần khớp…" className="h-8 min-w-48 flex-1" />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function LesionCard({ value, onChange }: { value: Lesion; onChange: (v: Lesion) => void }) {
  const set = (patch: Partial<Lesion>) => onChange({ ...value, ...patch });
  const vocab = useVocabulary();
  return (
    <div className="flex flex-col gap-5">
      <Field label="Loại tổn thương" count={value.types.length} hint="Tìm và chọn thuật ngữ trong bộ nền ILDS và giáo trình đã bổ sung.">
        <VocabTags options={vocab.options("lesionTypes")} value={value.types} onChange={(types) => set({ types })} placeholder="Tìm loại tổn thương" label={vocab.label} />
        <p className="text-xs text-muted-foreground">Có thể chọn nhiều loại tổn thương.</p>
      </Field>
      <Field label="Màu sắc" count={value.colors.length}>
        <VocabTags options={vocab.options("colors")} value={value.colors} onChange={(v) => set({ colors: v })} placeholder="Tìm màu sắc" label={vocab.label} />
      </Field>
      <Field label="Bề mặt" count={value.surfaces.length}>
        <VocabTags options={vocab.options("surfaces")} value={value.surfaces} onChange={(v) => set({ surfaces: v })} placeholder="Tìm bề mặt" label={vocab.label} />
      </Field>
      <div className={grid2}>
        <Field label="Vảy">
          <div className="flex flex-wrap items-center gap-2">
            <TriState label="Vảy" value={value.scale} onChange={(v) => set({ scale: v })} />
          </div>
        </Field>
        <Field label="Hình dạng" count={value.shape.length}>
          <VocabTags options={vocab.options("shapes")} value={value.shape} onChange={(v) => set({ shape: v })} placeholder="Tìm hình dạng" label={vocab.label} />
        </Field>
      </div>
      <Field label="Bờ" count={value.borders.length}>
        <VocabTags options={vocab.options("borders")} value={value.borders} onChange={(v) => set({ borders: v })} placeholder="Tìm bờ" label={vocab.label} />
      </Field>
      <Field label="Phân bố, sắp xếp" count={value.distribution.length}>
        <VocabTags options={vocab.options("distribution")} value={value.distribution} onChange={(v) => set({ distribution: v })} placeholder="Tìm phân bố" label={vocab.label} />
      </Field>
      <Field label="Vị trí" count={value.sites.length} hint="Tìm và chọn vùng ở cấp bất kỳ; chi tiết hơn vùng (mu, lòng, mặt duỗi…) ghi ở ô chi tiết. Vùng con vẫn khớp với vùng cha trong tài liệu.">
        <SitePicker sites={value.sites} notes={value.siteNotes ?? {}} onChange={(sites, siteNotes) => set({ sites, siteNotes })} />
      </Field>
      <div className={grid2}>
        <Field label="Sờ tổn thương" count={value.palpation?.length} hint="Các tính chất bác sĩ ghi nhận khi sờ: mềm, chắc, cứng, di động hoặc cố định.">
          <VocabTags options={vocab.options("palpation")} value={value.palpation ?? []} onChange={(palpation) => set({ palpation })} placeholder="Tìm tính chất" label={vocab.label} />
        </Field>
        <Field label="Độ sâu">
          <Input aria-label="Độ sâu" value={value.depth} onChange={(event) => set({ depth: event.target.value })} placeholder="Mô tả độ sâu" />
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Số lượng">
          <Input aria-label="Số lượng tổn thương" type="number" min={1} step={1} value={value.count} onChange={(event) => set({ count: event.target.value })} placeholder="Nhập số lượng" />
        </Field>
        <Field label="Kích thước (cm)">
          <div className="grid grid-cols-3 gap-2">
            <Input aria-label="Chiều dài" type="number" min={0} step="any" value={value.length} onChange={(event) => set({ length: event.target.value })} placeholder="Dài" />
            <Input aria-label="Chiều rộng" type="number" min={0} step="any" value={value.width} onChange={(event) => set({ width: event.target.value })} placeholder="Rộng" />
            <Input aria-label="Đường kính" type="number" min={0} step="any" value={value.diameter} onChange={(event) => set({ diameter: event.target.value })} placeholder="Đường kính" />
          </div>
        </Field>
      </div>
      <Field label="Mô tả khác" hint="Giữ nguyên mô tả chưa có trong danh mục; không tự thêm thuật ngữ vào bộ chuẩn.">
        <Textarea aria-label="Mô tả khác" value={value.other} onChange={(event) => set({ other: event.target.value })} placeholder="Mô tả thêm" className="min-h-20" />
      </Field>
    </div>
  );
}

export function LesionsStep({ value, onChange, extent, onExtent }: { value: Lesion[]; onChange: (v: Lesion[]) => void; extent: Extent; onExtent: (v: Extent) => void }) {
  const [activeId, setActiveId] = useState(value[0]?.id);
  const active = value.find((l) => l.id === activeId) ?? value[0];
  const add = () => {
    const l = newLesion();
    onChange([...value, l]);
    setActiveId(l.id);
  };
  const remove = (id: string) => {
    const rest = value.filter((l) => l.id !== id);
    onChange(rest.length ? rest : [newLesion()]);
    setActiveId(rest[0]?.id);
  };
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-3" role="tablist">
        {value.map((l, i) => (
          <button
            key={l.id}
            type="button"
            role="tab"
            aria-selected={l.id === active.id}
            onClick={() => setActiveId(l.id)}
            className={cn(
              "rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors",
              l.id === active.id ? "border-brand bg-brand-tint text-brand-tint-foreground" : "border-border text-muted-foreground hover:border-brand hover:text-brand"
            )}
          >
            Tổn thương {i + 1}
          </button>
        ))}
        <Button type="button" variant="ghost" size="sm" onClick={add}>
          <Plus /> Thêm
        </Button>
        <Button type="button" variant="ghost" size="sm" className="ml-auto hover:text-destructive" onClick={() => remove(active.id)}>
          <Trash2 /> Xoá
        </Button>
      </div>
      <LesionCard key={active.id} value={active} onChange={(l) => onChange(patchRow(value, l.id, l))} />
      <Field label="Diện tích da (%)" hint="Tổng diện tích da bị ảnh hưởng trên cơ thể, tính theo phần trăm.">
        <Input aria-label="Diện tích da" type="number" min={0} max={100} step="any" value={extent.bsa} onChange={(event) => onExtent({ ...extent, bsa: event.target.value })} className="max-w-32" />
      </Field>
    </div>
  );
}

export function SymptomsStep({ value, onChange }: { value: Symptoms; onChange: (v: Symptoms) => void }) {
  const set = (patch: Partial<Symptoms>) => onChange({ ...value, ...patch });
  const vocab = useVocabulary();
  const ids = Object.keys(value.items);
  const setItem = (id: string, patch: Partial<Symptoms["items"][string]>) => set({ items: { ...value.items, [id]: { ...value.items[id], ...patch } } });
  const remove = (id: string) => set({ items: Object.fromEntries(Object.entries(value.items).filter(([key]) => key !== id)) });
  return (
    <div className="flex flex-col gap-5">
      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold text-foreground">Cơ năng</h3>
        <p className="text-xs text-muted-foreground">Triệu chứng da, niêm mạc người bệnh kể. Chọn &quot;Không&quot; là dữ kiện âm tính khi so khớp.</p>
        <VocabPicker options={vocab.options("symptoms").filter((o) => !ids.includes(o.value))} value="" placeholder="Thêm triệu chứng"
          onChange={(id) => id && set({ items: { ...value.items, [id]: { state: "yes", severity: "" } } })} />
        {ids.length > 0 && (
          <ul className="flex flex-col divide-y divide-border rounded-xl border border-border">
            {ids.map((id) => (
              <li key={id} className="flex flex-wrap items-center gap-3 px-3 py-2">
                <span className="min-w-28 text-sm text-foreground">{vocab.label(id)}</span>
                <TriState label={vocab.label(id)} value={value.items[id].state} onChange={(state) => setItem(id, { state, severity: state === "yes" ? value.items[id].severity : "" })} />
                {value.items[id].state === "yes" && <ChipSingle options={OPTIONS.severity} value={value.items[id].severity} onChange={(severity) => setItem(id, { severity })} />}
                <Button type="button" variant="ghost" size="sm" className="ml-auto hover:text-destructive" aria-label={`Bỏ ${vocab.label(id)}`} onClick={() => remove(id)}>
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        )}
        <Input value={value.other} onChange={(e) => set({ other: e.target.value })} placeholder="Triệu chứng khác, diễn biến triệu chứng" className="h-9" />
      </section>
    </div>
  );
}

export function SignsStep({ signs, onSigns, symptoms, onSymptoms, general, onGeneral }: {
  signs: SignRow[]; onSigns: (v: SignRow[]) => void; symptoms: Symptoms; onSymptoms: (v: Symptoms) => void;
  general: GeneralExam; onGeneral: (v: GeneralExam) => void;
}) {
  const vocab = useVocabulary();
  const setGeneral = (patch: Partial<GeneralExam>) => onGeneral({ ...general, ...patch });
  const formatRange = ([low, high]: readonly [number, number]) => `${low}–${high}`.replace(/\./g, ",");
  const isAbnormal = (key: keyof GeneralExam) => {
    const range = VITALS[key].normal;
    const value = Number(general[key].replace(",", "."));
    return range !== null && general[key].trim() !== "" && !Number.isNaN(value) && (value < range[0] || value > range[1]);
  };
  const vitalInput = (key: keyof GeneralExam, width: string) => (
    <Input aria-label={VITALS[key].label} type="number" min={VITALS[key].min} max={VITALS[key].max} step="any" value={general[key]}
      aria-invalid={isAbnormal(key) || undefined}
      onChange={(e) => setGeneral({ [key]: e.target.value } as Partial<GeneralExam>)}
      className={cn("h-9 font-mono tabular-nums", width, isAbnormal(key) && "border-destructive text-destructive")} />
  );
  // dòng dưới ô: giới hạn bình thường, chuyển đỏ khi số nhập nằm ngoài giới hạn
  const normalNote = (keys: (keyof GeneralExam)[], text: string) => (
    <span className={cn("text-xs", keys.some(isAbnormal) ? "text-destructive" : "text-muted-foreground")}>
      {keys.some(isAbnormal) ? "Ngoài giới hạn " : "Bình thường "}{text}
    </span>
  );
  const vital = (key: keyof GeneralExam, label: string) => {
    const range = VITALS[key].normal;
    return (
      <Field label={label}>
        <div className="flex items-center gap-1.5">
          {vitalInput(key, "w-20")}
          <span className="text-xs text-muted-foreground">{VITALS[key].unit}</span>
        </div>
        {range && normalNote([key], formatRange(range))}
      </Field>
    );
  };
  return <div className="flex flex-col gap-5">
    <RowList title="Dấu hiệu khám" hint="Dấu hiệu hoặc kết quả nghiệm pháp do bác sĩ ghi nhận khi khám."
      rows={signs} onAdd={() => onSigns([...signs, newSign()])} onRemove={(id) => onSigns(signs.filter((row) => row.id !== id))}>
      {(row) => <div className="space-y-3">
        <div className="grid gap-4 @md:grid-cols-2">
          <VocabPicker value={row.name} onChange={(name) => onSigns(patchRow(signs, row.id, { name }))} options={vocab.options("signs")} placeholder="Tìm dấu hiệu" />
          <VocabPicker value={row.site} onChange={(site) => onSigns(patchRow(signs, row.id, { site }))} options={vocab.options("sites")} placeholder="Vị trí khám" />
        </div>
        <Field label="Kết quả khám">
          <ChipSingle options={["Dương tính", "Âm tính", "Chưa xác định"]} value={row.result} onChange={(result) => onSigns(patchRow(signs, row.id, { result }))} />
        </Field>
      </div>}
    </RowList>
    <section className="flex flex-col gap-4">
      <h3 className="text-sm font-semibold text-foreground">Toàn thân</h3>
      {/* số cột theo bề rộng khối (nằm giữa hai thanh bên), không theo màn hình */}
      <div className="@container"><div className="grid gap-4 @sm:grid-cols-2 @2xl:grid-cols-3">
        {vital("pulse", "Mạch")}
        {vital("temperature", "Nhiệt độ")}
        <Field label="Huyết áp">
          <div className="flex items-center gap-1.5">
            {vitalInput("systolic", "w-16")}
            <span className="text-muted-foreground">/</span>
            {vitalInput("diastolic", "w-16")}
            <span className="text-xs text-muted-foreground">mmHg</span>
          </div>
          {normalNote(["systolic", "diastolic"], `${formatRange(VITALS.systolic.normal)} / ${formatRange(VITALS.diastolic.normal)}`)}
        </Field>
        {vital("respiratoryRate", "Nhịp thở")}
        {vital("weight", "Cân nặng")}
      </div></div>
      <Field label="Triệu chứng, dấu hiệu khác" count={symptoms.systemic.length} hint="Những gì không phải tổn thương da: sốt, mệt, đau khớp, hạch to, rối loạn chức năng gan, thận… Gồm cả điều người bệnh kể và bác sĩ khám thấy.">
        <VocabTags options={vocab.options("systemic")} value={symptoms.systemic} onChange={(systemic) => onSymptoms({ ...symptoms, systemic })} placeholder="Tìm triệu chứng, dấu hiệu" label={vocab.label} />
      </Field>
    </section>
  </div>;
}

export function HistoryStep({ value, onChange }: { value: History; onChange: (v: History) => void }) {
  const set = (patch: Partial<History>) => onChange({ ...value, ...patch });
  const vocab = useVocabulary();
  return (
    <div className="flex flex-col gap-5">
      <Field label="Lý do khám">
        <Textarea aria-label="Lý do khám" value={value.chiefComplaint} onChange={(event) => set({ chiefComplaint: event.target.value })} placeholder="Người bệnh đến vì…" />
      </Field>
      <Field label="Quá trình bệnh" hint="Ghi lời kể của người bệnh, không tự suy diễn dữ kiện chưa được cung cấp.">
        <Textarea aria-label="Quá trình bệnh" value={value.courseDescription} onChange={(event) => set({ courseDescription: event.target.value })} placeholder="Mô tả quá trình bệnh" />
      </Field>
      <div className={grid2}>
        <Field label="Phẫu thuật đã có">
          <Input aria-label="Phẫu thuật đã có" value={value.surgery} onChange={(event) => set({ surgery: event.target.value })} placeholder="Phẫu thuật, vị trí" />
        </Field>
        <Field label="Thói quen">
          <Input aria-label="Thói quen" value={value.habits} onChange={(event) => set({ habits: event.target.value })} placeholder="Hút thuốc, đi xa…" />
        </Field>
      </div>
      <div className={grid2}>
        <Field label="Bệnh đã mắc" count={value.diseases.length}>
          <VocabTags value={value.diseases} onChange={(v) => set({ diseases: v })} options={vocab.options("diseases")} placeholder="Thêm bệnh" label={vocab.label} />
        </Field>
        <Field label="Dị ứng" count={value.allergies.length}>
          <VocabTags value={value.allergies} onChange={(v) => set({ allergies: v })} options={vocab.options("allergens")} placeholder="Thêm dị nguyên" label={vocab.label} />
        </Field>
      </div>

      <RowList title="Thuốc đang dùng" rows={value.drugs} onAdd={() => set({ drugs: [...value.drugs, newDrug()] })} onRemove={(id) => set({ drugs: value.drugs.filter((r) => r.id !== id) })}>
        {(r) => (
          <div className="grid gap-2 @md:grid-cols-[1fr_10rem]">
            <VocabPicker value={r.name} onChange={(v) => set({ drugs: patchRow(value.drugs, r.id, { name: v }) })} options={vocab.options("drugs")} placeholder="Tên thuốc" aria-label="Tên thuốc" />
            <Input value={r.duration} onChange={(e) => set({ drugs: patchRow(value.drugs, r.id, { duration: e.target.value }) })} placeholder="Thời gian dùng" className="h-9" />
          </div>
        )}
      </RowList>

      <Field label="Điều trị đã thử">
        <div className="flex flex-col gap-2">
          <Textarea value={value.treatments} onChange={(e) => set({ treatments: e.target.value })} placeholder="Thuốc, thời gian" />
          <ChipSingle options={OPTIONS.response} value={value.response} onChange={(v) => set({ response: v })} />
        </div>
      </Field>

      <Field label="Tiếp xúc, khởi phát" count={value.exposures.length}>
        <VocabTags options={vocab.options("exposures")} value={value.exposures} onChange={(v) => set({ exposures: v })} placeholder="Tìm yếu tố tiếp xúc" label={vocab.label} />
      </Field>

      <div className={grid2}>
        <Field label="Người xung quanh bị tương tự" hint="Người nhà, hàng xóm hoặc người tiếp xúc gần có tổn thương giống vậy; gợi ý bệnh lây.">
          <div className="flex flex-col gap-2">
            <TriState label="Người xung quanh bị tương tự" value={value.contact} onChange={(v) => set({ contact: v })} />
            {value.contact === "yes" && <Input value={value.contactWho} onChange={(e) => set({ contactWho: e.target.value })} placeholder="Quan hệ" className="h-9" />}
          </div>
        </Field>
        <Field label="Tiền sử gia đình">
          <Input value={value.family} onChange={(e) => set({ family: e.target.value })} placeholder="Bệnh trong gia đình" className="h-9" />
        </Field>
      </div>
    </div>
  );
}

export function TestsStep({ value, onChange }: { value: TestRow[]; onChange: (v: TestRow[]) => void }) {
  const vocab = useVocabulary();
  return (
    <RowList title="Xét nghiệm" rows={value} onAdd={() => onChange([...value, newTest()])} onRemove={(id) => onChange(value.filter((r) => r.id !== id))}>
      {(r) => {
        const set = (patch: Partial<TestRow>) => onChange(patchRow(value, r.id, patch));
        return (
          <div className="flex flex-col gap-3">
            <div className="grid gap-2 @lg:grid-cols-[1fr_9rem_10rem]">
              <VocabPicker value={r.name} onChange={(v) => set({ name: v })} options={vocab.options("tests")} placeholder="Tên xét nghiệm" aria-label="Tên xét nghiệm" />
              <SuggestInput value={r.specimen} onChange={(v) => set({ specimen: v })} options={OPTIONS.specimens} placeholder="Bệnh phẩm" aria-label="Bệnh phẩm" />
              <Input type="date" value={r.date} onChange={(e) => set({ date: e.target.value })} className="h-9 font-mono" aria-label="Ngày làm" />
            </div>
            <div className="grid gap-2 @lg:grid-cols-[1fr_7rem_6rem]">
              <VocabPicker value={r.site} onChange={(v) => set({ site: v })} options={vocab.options("sites")} placeholder="Vị trí lấy mẫu" aria-label="Vị trí lấy mẫu" />
              <Input value={r.value} onChange={(e) => set({ value: e.target.value })} placeholder="Giá trị" className="h-9 font-mono tabular-nums" />
              <Input value={r.unit} onChange={(e) => set({ unit: e.target.value })} placeholder="Đơn vị" className="h-9" />
            </div>
            <ChipSingle options={OPTIONS.testResults} value={r.result} onChange={(v) => set({ result: v })} />
            <Field label="Kết quả trong bộ chuẩn" count={r.findings?.length} hint="Ví dụ tế bào li gai, tế bào sừng đa nhân khổng lồ, có nấm khi soi KOH. Kết quả chọn ở đây được đưa thẳng vào so khớp.">
              <VocabTags options={vocab.options("testFindings")} value={r.findings ?? []} onChange={(findings) => set({ findings })} placeholder="Tìm kết quả xét nghiệm" label={vocab.label} />
            </Field>
            <Textarea value={r.description} onChange={(e) => set({ description: e.target.value })} placeholder="Mô tả, mô bệnh học" />
          </div>
        );
      }}
    </RowList>
  );
}

export function NotesStep({ value, onChange }: { value: DiagnosisInput["impression"]; onChange: (v: string) => void }) {
  return (
    <Field label="Nhận định ban đầu" hint="Không bắt buộc. Dùng để đối chiếu với gợi ý, không gửi vào bước so khớp.">
      <Textarea value={value} onChange={(e) => onChange(e.target.value)} placeholder="Chẩn đoán sơ bộ" className="min-h-32" />
    </Field>
  );
}
