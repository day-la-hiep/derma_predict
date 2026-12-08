"use client";

import { useMutation } from "@tanstack/react-query";
import { generateDiagnosisReport, suggestDiagnosis, type DiagnosisResult } from "../api";
import { DiagnosisImages } from "./DiagnosisImages";
import { useEffect, useState, useSyncExternalStore } from "react";
import { ChevronLeft, ChevronRight, RotateCcw, Sparkles, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Hint } from "@/components/ui/hint";
import { cn } from "@/lib/utils";
import { DISCLAIMER, STEPS, newDiagnosisInput, type StepId } from "../constants";
import type { DiagnosisCandidate, DiagnosisInput, DiagnosisPhoto, DiagnosisSource, Tri } from "../types";
import { CitedText } from "./CitedText";
import { MedicalRecord, summarizeLesion } from "./MedicalRecord";
import { useVocabulary } from "../vocabulary";
import { toExamReport } from "../report";
import type { ExamReportDraft } from "../types";
import { HistoryStep, LesionsStep, NotesStep, PatientStep, SignsStep, SymptomsStep, TestsStep } from "./DiagnosisSteps";

const triText = (label: string, v: Tri) => (v === "yes" ? label : v === "no" ? `Không ${label.toLowerCase()}` : "");

type Label = (id: string) => string;

// mỗi bước → danh sách dữ kiện đã nhập, dùng cho cột tóm tắt và số đếm trên thanh bước
function summarize(input: DiagnosisInput, label: Label): Record<StepId, string[]> {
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
      [label(t.name), t.result.toLowerCase(), t.value && `${t.value}${t.unit ? ` ${t.unit}` : ""}`, ...(t.findings ?? []).map(label)].filter(Boolean).join(" ")),
    notes: input.impression.trim() ? [input.impression.trim()] : [],
  };
}

function StepBar({ active, counts, onSelect }: { active: number; counts: number[]; onSelect: (i: number) => void }) {
  return (
    <ol className="flex flex-wrap gap-1.5">
      {STEPS.map((s, i) => (
        <li key={s.id}>
          <Hint content={s.hint}>
            <button
              type="button"
              onClick={() => onSelect(i)}
              aria-current={i === active ? "step" : undefined}
              className={cn(
                "flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors",
                i === active ? "border-brand bg-brand text-brand-foreground" : "border-border bg-card text-muted-foreground hover:border-brand hover:text-brand"
              )}
            >
              <span className="font-mono tabular-nums opacity-70">{i + 1}</span>
              {s.label}
              {counts[i] > 0 && (
                <span className={cn("rounded-full px-1.5 font-mono text-[10px] tabular-nums", i === active ? "bg-brand-foreground/20" : "bg-brand/10 text-brand")}>{counts[i]}</span>
              )}
            </button>
          </Hint>
        </li>
      ))}
    </ol>
  );
}

function CandidateCard({ c, rank, sources, selected, onSelect }: { c: DiagnosisCandidate; rank: number; sources: DiagnosisSource[]; selected?: boolean; onSelect?: () => void }) {
  return (
    <li className={cn("flex flex-col gap-2 rounded-xl border bg-background p-3", selected ? "border-brand bg-brand-tint" : "border-border")}>
      {onSelect && <Button type="button" variant={selected ? "brand" : "outline"} size="sm" aria-pressed={selected} disabled={!c.disease_id} onClick={onSelect}>{selected ? "Đã chọn" : "Chọn bệnh"}</Button>}
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-sm font-semibold text-foreground">
          <span className="mr-1.5 font-mono text-xs text-muted-foreground">{rank}</span>
          {c.name}
        </span>
        <Hint content="Điểm = tổng độ đặc hiệu (IDF) của các dữ kiện khớp với tài liệu. Độ tin cậy &quot;vừa&quot; khi khớp trọn một mẫu biểu hiện.">
          <span className="font-mono text-xs tabular-nums text-muted-foreground">
            {c.score.toFixed(1)} · {c.confidence}
          </span>
        </Hint>
      </div>
      {c.explanation && <p className="text-xs text-foreground"><CitedText text={c.explanation} sources={sources} /></p>}
      <FactLine label="Bổ sung" items={c.additionalInformation ?? []} tone="text-warning" />
      {c.evidence && <blockquote className="text-xs text-muted-foreground">{c.evidence.quote}<br />{c.evidence.title} · trang {c.evidence.original_page}</blockquote>}
      <FactLine label="Khớp" items={c.matched} tone="text-success" />
      <FactLine label="Lệch" items={c.contradicted} tone="text-destructive" />
      <FactLine label="Nên bổ sung" items={c.missing} tone="text-warning" />
    </li>
  );
}

function FactLine({ label, items, tone }: { label: string; items: string[]; tone: string }) {
  if (items.length === 0) return null;
  return (
    <p className="text-xs leading-relaxed">
      <span className={cn("font-medium", tone)}>{label}:</span> <span className="text-foreground">{items.join(", ")}</span>
    </p>
  );
}

// Nhớ tạm ca gần nhất trong trình duyệt để tải lại trang không mất dữ kiện; ảnh (File) không lưu được nên không giữ
const LAST_CASE_KEY = "derma-diagnosis-last-case";

interface LastCase {
  input: DiagnosisInput;
  step: number;
  result: DiagnosisResult | null;
  savedAt: string;
}

function readLastCase(): LastCase | null {
  const raw = localStorage.getItem(LAST_CASE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as LastCase;
  } catch (error) {
    console.warn("Bỏ ca đã lưu vì không đọc được", error);
    localStorage.removeItem(LAST_CASE_KEY);
    return null;
  }
}

const subscribeNothing = () => () => {};

// server không có localStorage: chỉ render form ở client để state khởi tạo từ ca đã lưu mà không lệch hydration
export function DiagnosisPage() {
  const isClient = useSyncExternalStore(subscribeNothing, () => true, () => false);
  if (!isClient) return null;
  return <DiagnosisWorkspace saved={readLastCase()} />;
}

interface ExamProps {
  initialInput?: DiagnosisInput;
  patientName?: string;
  onReport?: (draft: ExamReportDraft) => void;
  onInvalidate?: () => void;
}

export function DiagnosisExam({ initialInput, patientName, onReport, onInvalidate }: Required<Pick<ExamProps, "initialInput" | "onReport">> & Pick<ExamProps, "patientName" | "onInvalidate">) {
  return <DiagnosisWorkspace saved={null} initialInput={initialInput} patientName={patientName} onReport={onReport} onInvalidate={onInvalidate} />;
}

function DiagnosisWorkspace({ saved, initialInput, patientName, onReport, onInvalidate }: { saved: LastCase | null } & ExamProps) {
  const [input, setInput] = useState<DiagnosisInput>(() => (saved ? { ...newDiagnosisInput(), ...saved.input } : initialInput ?? newDiagnosisInput()));
  const [step, setStep] = useState(() => Math.min(saved?.step ?? 0, STEPS.length - 1));
  const [cameraActive, setCameraActive] = useState(false);
  const [photoSession, setPhotoSession] = useState(0);
  const [photos, setPhotos] = useState<DiagnosisPhoto[]>([]);
  const suggestion = useMutation({ mutationFn: suggestDiagnosis });
  const [savedResult, setSavedResult] = useState<DiagnosisResult | null>(saved?.result ?? null);
  const [restoredAt, setRestoredAt] = useState<string | null>(saved?.savedAt ?? null);
  const data = suggestion.data ?? savedResult;
  const result = data?.candidates;
  const [selectedDisease, setSelectedDisease] = useState<string | null>(null);
  const reportGeneration = useMutation({
    mutationFn: ({ form, diseaseId }: { form: DiagnosisInput; diseaseId: string }) => generateDiagnosisReport(form, diseaseId),
    onSuccess: (generated, variables) => {
      onReport?.(toExamReport(variables.form, generated, summarize(variables.form, vocab.label), vocab.label, patientName));
    },
  });
  const busy = suggestion.isPending || reportGeneration.isPending;

  // kết quả cũ không còn đúng khi dữ kiện đổi
  const clearResult = () => { onInvalidate?.(); suggestion.reset(); setSavedResult(null); setSelectedDisease(null); reportGeneration.reset(); };
  const set = <K extends keyof DiagnosisInput>(key: K) => (v: DiagnosisInput[K]) => { clearResult(); setInput((prev) => ({ ...prev, [key]: v })); };
  const vocab = useVocabulary();
  const summary = summarize(input, vocab.label);
  const counts = STEPS.map((s) => summary[s.id].length);
  const filled = counts.slice(0, -1).reduce((a, b) => a + b, 0);
  const current = STEPS[step];

  useEffect(() => {
    if (onReport) return;
    // form trống thì không giữ gì, tránh lần sau báo "đã mở lại ca" rỗng
    if (filled === 0 && !data) {
      localStorage.removeItem(LAST_CASE_KEY);
      return;
    }
    const lastCase: LastCase = { input, step, result: data ?? null, savedAt: new Date().toISOString() };
    localStorage.setItem(LAST_CASE_KEY, JSON.stringify(lastCase));
  }, [filled, input, step, data, onReport]);

  const reset = () => {
    setInput(initialInput ?? newDiagnosisInput());
    setPhotos([]);
    setCameraActive(false);
    setPhotoSession((value) => value + 1);
    clearResult();
    setRestoredAt(null);
    setStep(0);
  };

  const clearAll = () => {
    if (!window.confirm("Xoá toàn bộ dữ kiện, ảnh, kết quả gợi ý và ca đang nhớ tạm? Không khôi phục được.")) return;
    reset();
    // xoá ngay, không đợi effect lưu chạy lại
    if (!onReport) localStorage.removeItem(LAST_CASE_KEY);
  };

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-wide text-muted-foreground">Hỗ trợ chẩn đoán</p>
          <h2 className="font-serif text-2xl font-bold tracking-tight text-foreground">{onReport ? "Thăm khám" : "Chẩn đoán"}</h2>
        </div>
        {restoredAt && (
          <p className="text-xs text-muted-foreground">
            Đã mở lại ca gần nhất (lưu lúc {new Date(restoredAt).toLocaleString("vi-VN")}). Ảnh không được lưu.
          </p>
        )}
        <Hint content="Xoá toàn bộ dữ kiện đã nhập và kết quả gợi ý, kể cả ca đang nhớ tạm.">
          <Button type="button" variant="ghost" size="sm" onClick={reset} disabled={busy}>
            <RotateCcw /> Nhập lại
          </Button>
        </Hint>
        <Hint content="Xoá hết dữ kiện, ảnh, kết quả và ca đang nhớ tạm trong trình duyệt (có hỏi xác nhận).">
          <Button type="button" variant="destructive" size="sm" onClick={clearAll} disabled={busy}>
            <Trash2 /> Xoá toàn bộ
          </Button>
        </Hint>
      </div>

      {vocab.error && (
        <p className="rounded-xl border border-destructive/40 bg-destructive/5 px-3 py-2 text-xs text-destructive">
          Không tải được Controlled Vocabulary, các ô thuật ngữ đang trống.
        </p>
      )}

      <StepBar active={step} counts={counts} onSelect={setStep} />

      <fieldset disabled={busy} className={cn("grid min-w-0 items-start gap-4", !onReport && "lg:grid-cols-[minmax(0,1fr)_340px]")}>
        <section className="flex flex-col gap-5 rounded-xl border border-border bg-card p-5">
          <h2 className="font-serif text-lg font-semibold text-foreground">{current.label}</h2>
          {current.id === "patient" && <PatientStep value={input.patient} onChange={set("patient")} />}
          {current.id === "lesions" && <LesionsStep value={input.lesions} onChange={set("lesions")} extent={input.extent} onExtent={set("extent")} />}
          {current.id === "symptoms" && <>
            <SymptomsStep value={input.symptoms} onChange={set("symptoms")} />
            <SignsStep signs={input.signs} onSigns={set("signs")} symptoms={input.symptoms} onSymptoms={set("symptoms")} general={input.general} onGeneral={set("general")} />
          </>}
          {current.id === "history" && <HistoryStep value={input.history} onChange={set("history")} />}
          {current.id === "tests" && <TestsStep value={input.tests} onChange={set("tests")} />}
          {current.id === "notes" && <NotesStep value={input.impression} onChange={set("impression")} />}

          {current.id === "lesions" && <DiagnosisImages key={photoSession} photos={photos} onCameraStateChange={setCameraActive} disabled={busy} onChange={(next) => { setPhotos(next); clearResult(); }} />}

          <div className="flex items-center justify-between border-t border-border pt-4">
            <Button type="button" variant="outline" size="sm" disabled={step === 0} onClick={() => setStep(step - 1)}>
              <ChevronLeft /> Trước
            </Button>
            {step < STEPS.length - 1 && (
              <Button type="button" variant="outline" size="sm" onClick={() => setStep(step + 1)}>
                Tiếp <ChevronRight />
              </Button>
            )}
          </div>
        </section>

        <aside className={cn("flex flex-col gap-4", !onReport && "lg:sticky lg:top-4")}>
          <section className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
            <div className="flex items-baseline justify-between">
              <h2 className="text-sm font-semibold text-foreground">Dữ kiện</h2>
              <span className="font-mono text-xs tabular-nums text-muted-foreground">{filled}</span>
            </div>
            {filled === 0 ? (
              <p className="text-xs text-muted-foreground">Chưa nhập</p>
            ) : (
              <dl className="flex max-h-72 flex-col gap-2 overflow-y-auto pr-1">
                {STEPS.filter((s) => s.id !== "notes" && summary[s.id].length > 0).map((s) => (
                  <div key={s.id}>
                    <dt className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{s.label}</dt>
                    <dd className="text-xs leading-relaxed text-foreground">{summary[s.id].join(" · ")}</dd>
                  </div>
                ))}
              </dl>
            )}
            <Hint content="Đối chiếu dữ kiện với graph tri thức từ sách và trả về tối đa 3 bệnh phù hợp. Có thể bấm lại sau khi nhập thêm.">
              <Button type="button" variant="brand" disabled={(filled === 0 && photos.length === 0) || busy || cameraActive} onClick={() => { clearResult(); suggestion.mutate({ input, photos, includeClinical: filled > 0, predictOnly: !!onReport }); }}>
                <Sparkles /> {suggestion.isPending ? "Đang chạy…" : onReport ? "Dự đoán" : "Gợi ý"}
              </Button>
            </Hint>
          </section>

          {suggestion.isError && <p role="alert" className="text-xs text-destructive">Chưa chạy được pipeline, vui lòng thử lại.</p>}
          {data?.warning && <p role="status" className="text-xs text-warning">{data.warning}</p>}
          {data?.imagePredictions?.map((prediction, i) => <section key={i} className="space-y-2 rounded-xl border border-border bg-card p-4">
            <h2 className="text-sm font-semibold">Ảnh {i + 1} · CNN</h2>
            <p className="truncate text-xs text-muted-foreground">{prediction.name}</p>
            {prediction.warning && <p className="text-xs text-warning">{prediction.warning}</p>}
            <ol className="space-y-1">{prediction.top.map((item) => <li key={item.disease} className="flex justify-between gap-2 text-xs">
              <span>{item.disease}</span><span className="font-mono tabular-nums">{(item.confidence * 100).toFixed(1)}%</span>
            </li>)}</ol>
            <p className="text-[11px] text-muted-foreground">Điểm CNN không phải xác suất mắc bệnh. Kết quả là gợi ý hỗ trợ từ ảnh, không phải chẩn đoán y khoa.</p>
          </section>)}
          {result && data?.steps.includes("graph_match") && (
            <section className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-foreground">Bệnh phù hợp</h2>
                <div className="flex gap-1.5">
                  
                  <Hint content={DISCLAIMER}>
                    <Badge variant="brand">gợi ý</Badge>
                  </Hint>
                </div>
              </div>
              {result.length === 0 && <p className="text-xs text-muted-foreground">Chưa có bệnh khớp đủ dữ kiện trong graph.</p>}
              <ol className="flex flex-col gap-2">
                {result.map((c, i) => (
                  <CandidateCard key={c.disease_id ?? c.name} c={c} rank={i + 1} sources={data?.sources ?? []}
                    selected={selectedDisease === c.disease_id}
                    onSelect={onReport ? () => { onInvalidate?.(); setSelectedDisease(c.disease_id ?? null); reportGeneration.reset(); } : undefined} />
                ))}
              </ol>
              {onReport && <Button type="button" variant="brand" disabled={!selectedDisease || busy}
                onClick={() => selectedDisease && reportGeneration.mutate({ form: input, diseaseId: selectedDisease })}>
                <Sparkles /> {reportGeneration.isPending ? "Đang tạo…" : "Tạo báo cáo"}
              </Button>}
              {reportGeneration.isError && <p role="alert" className="text-xs text-destructive">Chưa tạo được báo cáo. Dữ kiện vẫn được giữ, vui lòng thử lại.</p>}
              {reportGeneration.isSuccess && <p role="status" className="text-xs text-success">Đã điền bản nháp vào phiếu kết luận. Bác sĩ kiểm tra và chỉnh sửa trước khi hoàn thành.</p>}
              <p className="text-[11px] leading-relaxed text-muted-foreground">{DISCLAIMER}</p>
            </section>
          )}
        </aside>
      </fieldset>

      {onReport ? reportGeneration.data && <MedicalRecord input={input} record={reportGeneration.data.record} sources={reportGeneration.data.sources} label={vocab.label} patientName={patientName} />
        : data?.record && <MedicalRecord input={input} record={data.record} sources={data.sources ?? []} label={vocab.label} />}
    </div>
  );
}
