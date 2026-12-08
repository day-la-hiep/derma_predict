"use client";

import { cloneElement, isValidElement, type ReactElement } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ChipMulti, ChipSingle, TriState, VocabPicker, VocabTags, useVocabulary, newLesion, newTest, newSign, newNerve, newMotorSensory, OPTIONS, VITALS, type DiagnosisInput } from "@/features/diagnosis";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  const control = isValidElement(children) && (children.type === Input || children.type === Textarea)
    ? cloneElement(children as ReactElement<{ "aria-label"?: string }>, { "aria-label": (children.props as { "aria-label"?: string })["aria-label"] ?? label })
    : children;
  return <div role="group" aria-label={label} className="flex min-w-0 flex-col gap-1.5 text-xs font-medium text-muted-foreground"><span>{label}</span>{control}</div>;
}

function Part({ number, title, hint, children, open = false }: { number: string; title: string; hint: string; children: React.ReactNode; open?: boolean }) {
  return <details open={open} className="group border-b border-border last:border-0">
    <summary className="flex cursor-pointer list-none items-baseline gap-3 px-5 py-4 marker:hidden">
      <span className="font-mono text-xs text-brand">{number}</span>
      <span className="flex-1"><span className="block font-serif text-lg font-semibold text-foreground">{title}</span><span className="mt-1 block text-xs text-muted-foreground">{hint}</span></span>
      <Plus className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-45" />
    </summary>
    <div className="space-y-4 px-5 pb-5">{children}</div>
  </details>;
}

/** Form riêng cho lần khám; thông tin tiếp nhận chỉ được hiển thị ở phần cố định của trang. */
export function ClinicalExamFields({ input, onChange, disabled }: { input: DiagnosisInput; onChange: (value: DiagnosisInput) => void; disabled: boolean }) {
  const vocab = useVocabulary();
  const set = <K extends keyof DiagnosisInput>(key: K, value: DiagnosisInput[K]) => onChange({ ...input, [key]: value });
  const history = (patch: Partial<DiagnosisInput["history"]>) => set("history", { ...input.history, ...patch });
  const symptoms = (patch: Partial<DiagnosisInput["symptoms"]>) => set("symptoms", { ...input.symptoms, ...patch });
  const lesion = (id: string, patch: Partial<DiagnosisInput["lesions"][number]>) => set("lesions", input.lesions.map((row) => row.id === id ? { ...row, ...patch } : row));
  const test = (id: string, patch: Partial<DiagnosisInput["tests"][number]>) => set("tests", input.tests.map((row) => row.id === id ? { ...row, ...patch } : row));
  const symptomIds = Object.keys(input.symptoms.items);
  return <fieldset disabled={disabled} className="min-w-0">
    {vocab.error && <p role="alert" className="border-b border-border px-5 py-3 text-sm text-destructive">Không tải được danh mục thuật ngữ. Dữ kiện đã nhập vẫn được giữ.</p>}
    <Part number="01" title="Hỏi bệnh bổ sung" hint="Ghi nhận mới trong lần khám; lý do đến khám đã có ở phần tiếp nhận." open>
      <Field label="Diễn biến bệnh"><Textarea aria-label="Diễn biến bệnh" rows={3} value={input.history.courseDescription} onChange={(e) => history({ courseDescription: e.target.value })} placeholder="Khởi phát, diễn biến, yếu tố làm tăng hoặc giảm triệu chứng…" /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Điều trị đã dùng"><Textarea aria-label="Điều trị đã dùng" value={input.history.treatments} onChange={(e) => history({ treatments: e.target.value })} /></Field>
        <Field label="Đáp ứng điều trị"><Textarea aria-label="Đáp ứng điều trị" value={input.history.response} onChange={(e) => history({ response: e.target.value })} /></Field>
        <Field label="Tiền sử phẫu thuật"><Input value={input.history.surgery} onChange={(e) => history({ surgery: e.target.value })} /></Field>
        <Field label="Tiền sử gia đình"><Input value={input.history.family} onChange={(e) => history({ family: e.target.value })} /></Field>
        <Field label="Thói quen liên quan"><Input value={input.history.habits} onChange={(e) => history({ habits: e.target.value })} /></Field>
        <Field label="Yếu tố tiếp xúc"><VocabTags options={vocab.options("exposures")} value={input.history.exposures} onChange={(exposures) => history({ exposures })} placeholder="Thêm yếu tố tiếp xúc" label={vocab.label} /></Field>
        <Field label="Nghề nghiệp (nếu chưa ghi nhận)"><Input value={input.patient.occupation} onChange={(e) => set("patient", { ...input.patient, occupation: e.target.value })} /></Field>
        <Field label="Nơi sống (nếu chưa ghi nhận)"><Input value={input.patient.region} onChange={(e) => set("patient", { ...input.patient, region: e.target.value })} /></Field>
      </div>
      <Field label="Trạng thái sinh lý ghi nhận thêm"><ChipMulti options={OPTIONS.states} value={input.patient.states} onChange={(states) => set("patient", { ...input.patient, states })} /></Field>
      <Field label="Người xung quanh có biểu hiện tương tự"><TriState label="Người xung quanh có biểu hiện tương tự" value={input.history.contact} onChange={(contact) => history({ contact })} /></Field>
      {input.history.contact === "yes" && <Field label="Người tiếp xúc"><Input value={input.history.contactWho} onChange={(e) => history({ contactWho: e.target.value })} /></Field>}
    </Part>
    <Part number="02" title="Tổn thương hiện tại" hint="Mỗi tổn thương có hình thái và vị trí riêng; ô trống là chưa ghi nhận." open>
      {input.lesions.map((row, index) => <div key={row.id} className="space-y-4 rounded-lg border border-border bg-background p-4">
        <div className="flex items-center justify-between"><h3 className="text-sm font-semibold">Tổn thương {index + 1}</h3><Button type="button" variant="ghost" size="icon-xs" aria-label={`Bỏ tổn thương ${index + 1}`} onClick={() => set("lesions", input.lesions.filter((item) => item.id !== row.id))}><Trash2 /></Button></div>
        <Field label="Hình thái"><VocabTags options={vocab.options("lesionTypes")} value={row.types} onChange={(types) => lesion(row.id, { types })} placeholder="Tìm hình thái tổn thương" label={vocab.label} /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Màu sắc"><VocabTags options={vocab.options("colors")} value={row.colors} onChange={(colors) => lesion(row.id, { colors })} placeholder="Tìm màu sắc" label={vocab.label} /></Field>
          <Field label="Bề mặt"><VocabTags options={vocab.options("surfaces")} value={row.surfaces} onChange={(surfaces) => lesion(row.id, { surfaces })} placeholder="Tìm bề mặt" label={vocab.label} /></Field>
          <Field label="Hình dạng"><VocabTags options={vocab.options("shapes")} value={row.shape} onChange={(shape) => lesion(row.id, { shape })} placeholder="Tìm hình dạng" label={vocab.label} /></Field>
          <Field label="Bờ"><VocabTags options={vocab.options("borders")} value={row.borders} onChange={(borders) => lesion(row.id, { borders })} placeholder="Tìm bờ tổn thương" label={vocab.label} /></Field>
          <Field label="Phân bố"><VocabTags options={vocab.options("distribution")} value={row.distribution} onChange={(distribution) => lesion(row.id, { distribution })} placeholder="Tìm phân bố" label={vocab.label} /></Field>
          <Field label="Sờ tổn thương"><VocabTags options={vocab.options("palpation")} value={row.palpation} onChange={(palpation) => lesion(row.id, { palpation })} placeholder="Tìm tính chất" label={vocab.label} /></Field>
        </div>
        <Field label="Vị trí"><VocabTags options={vocab.options("sites")} value={row.sites} onChange={(sites) => lesion(row.id, { sites })} placeholder="Tìm vị trí tổn thương" label={vocab.label} /></Field>
        {row.sites.map((site) => <div key={site} className="grid items-center gap-2 sm:grid-cols-[8rem_1fr]">
          <span className="text-xs text-muted-foreground">{vocab.label(site)}</span><Input aria-label={`Chi tiết vị trí ${vocab.label(site)}`} placeholder="Bên trái/phải, mặt duỗi/gấp…" value={row.siteNotes[site]?.detail ?? ""} onChange={(e) => lesion(row.id, { siteNotes: { ...row.siteNotes, [site]: { laterality: row.siteNotes[site]?.laterality ?? "", detail: e.target.value } } })} />
        </div>)}
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {(["length", "width", "diameter", "count"] as const).map((key) => <Field key={key} label={{ length: "Dài (cm)", width: "Rộng (cm)", diameter: "Đường kính (cm)", count: "Số lượng" }[key]}><Input type="number" min={0} step="any" value={row[key]} onChange={(e) => lesion(row.id, { [key]: e.target.value })} /></Field>)}
        </div>
        <div className="grid gap-4 sm:grid-cols-2"><Field label="Vảy"><TriState label="Vảy" value={row.scale} onChange={(scale) => lesion(row.id, { scale })} /></Field><Field label="Độ sâu"><Input value={row.depth} onChange={(e) => lesion(row.id, { depth: e.target.value })} /></Field></div>
        <Field label="Mô tả bổ sung"><Textarea aria-label={`Mô tả tổn thương ${index + 1}`} value={row.other} onChange={(e) => lesion(row.id, { other: e.target.value })} /></Field>
      </div>)}
      <Button type="button" variant="outline" size="sm" onClick={() => set("lesions", [...input.lesions, newLesion()])}><Plus /> Thêm tổn thương</Button>
      <Field label="Diện tích da tổn thương (%)"><Input type="number" min={0} max={100} value={input.extent.bsa} onChange={(e) => set("extent", { ...input.extent, bsa: e.target.value })} /></Field>
    </Part>
    <Part number="03" title="Triệu chứng & khám toàn thân" hint="Ghi rõ có, không hoặc chưa xác định; không tự coi ô trống là âm tính.">
      <VocabPicker options={vocab.options("symptoms").filter((item) => !symptomIds.includes(item.value))} value="" onChange={(id) => id && symptoms({ items: { ...input.symptoms.items, [id]: { state: "yes", severity: "" } } })} placeholder="Thêm triệu chứng" />
      {symptomIds.map((id) => <div key={id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3"><span className="text-sm">{vocab.label(id)}</span><TriState label={vocab.label(id)} value={input.symptoms.items[id].state} onChange={(state) => symptoms({ items: { ...input.symptoms.items, [id]: { ...input.symptoms.items[id], state } } })} /><ChipSingle options={OPTIONS.severity} value={input.symptoms.items[id].severity} onChange={(severity) => symptoms({ items: { ...input.symptoms.items, [id]: { ...input.symptoms.items[id], severity } } })} /></div>)}
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Thời gian xuất hiện"><Input value={input.symptoms.duration} onChange={(e) => symptoms({ duration: e.target.value })} /></Field><Field label="Đơn vị"><ChipSingle options={OPTIONS.durationUnit} value={input.symptoms.durationUnit} onChange={(durationUnit) => symptoms({ durationUnit })} /></Field></div>
      <Field label="Diễn tiến"><ChipSingle options={OPTIONS.course} value={input.symptoms.course} onChange={(course) => symptoms({ course })} /></Field>
      <Field label="Triệu chứng khác"><Textarea value={input.symptoms.other} onChange={(e) => symptoms({ other: e.target.value })} /></Field>
      <Field label="Biểu hiện toàn thân"><VocabTags options={vocab.options("systemic")} value={input.symptoms.systemic} onChange={(systemic) => symptoms({ systemic })} placeholder="Thêm biểu hiện toàn thân" label={vocab.label} /></Field>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">{(Object.keys(VITALS) as (keyof DiagnosisInput["general"])[]).map((key) => <Field key={key} label={`${VITALS[key].label} (${VITALS[key].unit})`}><Input aria-label={VITALS[key].label} type="number" min={VITALS[key].min} max={VITALS[key].max} step="any" value={input.general[key]} onChange={(e) => set("general", { ...input.general, [key]: e.target.value })} /></Field>)}</div>
      {input.signs.map((row, index) => <div key={row.id} className="grid gap-3 rounded-lg border border-border p-3 sm:grid-cols-2"><Field label={`Nghiệm pháp ${index + 1}`}><VocabPicker value={row.name} options={vocab.options("signs")} onChange={(name) => set("signs", input.signs.map((item) => item.id === row.id ? { ...item, name } : item))} placeholder="Chọn nghiệm pháp" /></Field><Field label="Kết quả"><ChipSingle options={OPTIONS.signResults} value={row.result} onChange={(result) => set("signs", input.signs.map((item) => item.id === row.id ? { ...item, result } : item))} /></Field></div>)}
      <Button type="button" variant="outline" size="sm" onClick={() => set("signs", [...input.signs, newSign()])}><Plus /> Thêm nghiệm pháp</Button>

      <details className="rounded-lg border border-border p-3"><summary className="cursor-pointer text-sm font-medium">Khám thần kinh, vận động và cảm giác (khi cần)</summary><div className="mt-4 space-y-4">
        {input.nerves.map((row, index) => <div key={row.id} className="grid gap-3 border-b border-border pb-3 sm:grid-cols-2">
          <Field label={`Dây thần kinh ${index + 1}`}><Input value={row.nerve} onChange={(e) => set("nerves", input.nerves.map((item) => item.id === row.id ? { ...item, nerve: e.target.value } : item))} /></Field>
          <Field label="Bên"><ChipSingle options={OPTIONS.nerveSide} value={row.side} onChange={(side) => set("nerves", input.nerves.map((item) => item.id === row.id ? { ...item, side } : item))} /></Field>
          <Field label="Thần kinh to"><TriState label="Thần kinh to" value={row.enlarged} onChange={(enlarged) => set("nerves", input.nerves.map((item) => item.id === row.id ? { ...item, enlarged } : item))} /></Field>
          <Field label="Đau khi sờ"><TriState label="Đau khi sờ" value={row.tender} onChange={(tender) => set("nerves", input.nerves.map((item) => item.id === row.id ? { ...item, tender } : item))} /></Field>
          <Button type="button" variant="ghost" size="sm" onClick={() => set("nerves", input.nerves.filter((item) => item.id !== row.id))}>Bỏ dòng</Button>
        </div>)}
        <Button type="button" variant="outline" size="sm" onClick={() => set("nerves", [...input.nerves, newNerve()])}><Plus /> Thêm dây thần kinh</Button>
        {input.motorSensory.map((row) => <div key={row.id} className="grid gap-3 sm:grid-cols-2"><Field label="Vùng khám vận động / cảm giác"><Input value={row.site} onChange={(e) => set("motorSensory", input.motorSensory.map((item) => item.id === row.id ? { ...item, site: e.target.value } : item))} /></Field><Field label="Kết quả"><ChipSingle options={OPTIONS.motorResults} value={row.result} onChange={(result) => set("motorSensory", input.motorSensory.map((item) => item.id === row.id ? { ...item, result } : item))} /></Field><Button type="button" variant="ghost" size="sm" onClick={() => set("motorSensory", input.motorSensory.filter((item) => item.id !== row.id))}>Bỏ dòng</Button></div>)}
        <Button type="button" variant="outline" size="sm" onClick={() => set("motorSensory", [...input.motorSensory, newMotorSensory()])}><Plus /> Thêm vùng vận động / cảm giác</Button>
      </div></details>
    </Part>
    <Part number="04" title="Cận lâm sàng" hint="Chỉ nhập xét nghiệm đã thực hiện. Đề nghị xét nghiệm sẽ được ghi riêng ở phiếu kết luận.">
      {input.tests.map((row, index) => <div key={row.id} className="space-y-3 rounded-lg border border-border p-4">
        <div className="flex items-center justify-between"><h3 className="text-sm font-semibold">Xét nghiệm {index + 1}</h3><Button type="button" variant="ghost" size="icon-xs" aria-label={`Bỏ xét nghiệm ${index + 1}`} onClick={() => set("tests", input.tests.filter((item) => item.id !== row.id))}><Trash2 /></Button></div>
        <Field label="Xét nghiệm"><VocabPicker value={row.name} onChange={(name) => test(row.id, { name })} options={vocab.options("tests")} placeholder="Chọn xét nghiệm" /></Field>
        <div className="grid grid-cols-2 gap-3"><Field label="Bệnh phẩm"><Input value={row.specimen} onChange={(e) => test(row.id, { specimen: e.target.value })} /></Field><Field label="Vị trí lấy mẫu"><Input value={row.site} onChange={(e) => test(row.id, { site: e.target.value })} /></Field><Field label="Ngày thực hiện"><Input type="date" value={row.date} onChange={(e) => test(row.id, { date: e.target.value })} /></Field><Field label="Kết quả"><ChipSingle options={OPTIONS.testResults} value={row.result} onChange={(result) => test(row.id, { result })} /></Field><Field label="Giá trị"><Input value={row.value} onChange={(e) => test(row.id, { value: e.target.value })} /></Field><Field label="Đơn vị"><Input value={row.unit} onChange={(e) => test(row.id, { unit: e.target.value })} /></Field></div>
        <Field label="Dấu hiệu xét nghiệm"><VocabTags options={vocab.options("testFindings")} value={row.findings} onChange={(findings) => test(row.id, { findings })} placeholder="Thêm dấu hiệu xét nghiệm" label={vocab.label} /></Field>
        <Field label="Mô tả kết quả"><Textarea value={row.description} onChange={(e) => test(row.id, { description: e.target.value })} /></Field>
      </div>)}
      <Button type="button" variant="outline" size="sm" onClick={() => set("tests", [...input.tests, newTest()])}><Plus /> Thêm xét nghiệm</Button>
    </Part>
    <Part number="05" title="Nhận định ban đầu" hint="Giả thuyết của bác sĩ, không được dùng làm bằng chứng tính điểm."><Textarea aria-label="Nhận định ban đầu" value={input.impression} onChange={(e) => set("impression", e.target.value)} /></Part>
  </fieldset>;
}
