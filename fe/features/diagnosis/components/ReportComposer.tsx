"use client";

import { Check, CheckCircle2, ClipboardList, Loader2, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import type { DiagnosisCandidate, DiagnosisSource } from "../types";
import { useVocabulary, type VocabOption } from "../vocabulary";
import { CitedText } from "./CitedText";
import { VocabPicker } from "./fields";
import { ReportInstructions } from "./ReportInstructions";
import { ScoreBreakdown } from "./ScoreViews";

export function ReportComposer({ candidates, sources, selected, onSelect, instructions, onInstructionsChange, busy, generating, onGenerate, hasImages = false, predictionComplete = false, predicting = false, canPredict = true, onPredict, predictionWarning, children }: {
  candidates: DiagnosisCandidate[];
  sources: DiagnosisSource[];
  selected: string | null;
  onSelect: (id: string | null) => void;
  instructions: string;
  onInstructionsChange: (value: string) => void;
  busy: boolean;
  generating: boolean;
  onGenerate: () => void;
  hasImages?: boolean;
  predictionComplete?: boolean;
  predicting?: boolean;
  canPredict?: boolean;
  onPredict?: () => void;
  predictionWarning?: string | null;
  children?: React.ReactNode;
}) {
  const vocabulary = useVocabulary();
  const catalog = vocabulary.options("diseases");
  const suggested: VocabOption[] = candidates.filter((item) => item.disease_id).map((item, index) => ({
    value: item.disease_id!, label: item.name, badge: `Gợi ý ${index + 1}`,
    search: catalog.find((option) => option.value === item.disease_id)?.search,
  }));
  const suggestedIds = new Set(suggested.map((item) => item.value));
  const options = [...suggested, ...catalog.filter((item) => !suggestedIds.has(item.value))];
  const candidate = candidates.find((item) => item.disease_id === selected);
  return <section aria-label="Tạo báo cáo" className="space-y-4 rounded-xl border border-border bg-card p-4">
    <h3 className="flex items-center gap-2 text-sm font-semibold"><ClipboardList className="size-4 text-brand" /> Gợi ý bệnh & tạo báo cáo</h3>
    {onPredict && <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
      <div><p className="text-sm font-medium">1. Dự đoán từ dữ kiện khám</p><p className="mt-1 text-xs text-muted-foreground">Chạy dự đoán để xem các bệnh gợi ý bên dưới.</p></div>
      <Button type="button" variant="brand" disabled={busy || !canPredict} onClick={onPredict}>
        {predicting ? <Loader2 className="animate-spin" /> : <Sparkles />}{predicting ? "Đang dự đoán…" : predictionComplete ? "Dự đoán lại" : "Dự đoán bệnh"}
      </Button>
    </div>}
    <div role="status" aria-live="polite">
      {predicting ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" />Đang đối chiếu dữ kiện, vui lòng chờ…</p>
        : predictionComplete && (suggested.length ? <div className="rounded-lg border border-success/30 bg-success/10 p-3 text-success"><p className="flex items-center gap-2 text-sm font-semibold"><CheckCircle2 className="size-4" />Đã có {suggested.length} bệnh gợi ý</p><p className="mt-1 text-xs">Chọn một bệnh bên dưới hoặc tìm bệnh khác để tạo báo cáo.</p></div>
          : <p className="rounded-lg border border-warning/30 bg-warning/10 p-3 text-sm text-warning">Đã chạy dự đoán, chưa tìm thấy bệnh phù hợp từ dữ kiện hiện tại. Có thể bổ sung dữ kiện hoặc chọn bệnh từ danh mục.</p>)}
    </div>
    {predictionWarning && <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Lưu ý dữ kiện chưa tính điểm</summary><p className="mt-2 leading-relaxed">{predictionWarning}</p></details>}
    <fieldset disabled={busy} className="min-w-0 space-y-3">
      <div className="space-y-3">
        <p className="text-sm font-medium">{onPredict ? "2. " : ""}Chọn bệnh cho báo cáo</p>
        {suggested.length > 0 && <div role="radiogroup" aria-label="Bệnh gợi ý" className="space-y-2">
          {suggested.map((item, index) => <button key={item.value} type="button" role="radio" aria-checked={selected === item.value}
            onClick={() => onSelect(item.value)} className={cn("flex w-full items-center gap-3 rounded-lg border p-3 text-left transition-colors", selected === item.value ? "border-brand bg-brand-tint text-brand-tint-foreground" : "border-border bg-background hover:bg-accent")}>
            <span className="font-mono text-xs text-muted-foreground">{index + 1}</span>
            <span className="min-w-0 flex-1"><span className="block text-sm font-semibold">{item.label}</span><span className="mt-1 flex items-center gap-1 text-[11px] text-muted-foreground"><Sparkles className="size-3" aria-hidden="true" />Gợi ý dự đoán · Điểm tổng {candidates.find((c) => c.disease_id === item.value)?.score.toFixed(2)}</span></span>
            {selected === item.value ? <span className="inline-flex items-center gap-1 text-xs font-medium"><Check className="size-4" />Đã chọn</span> : <span className="text-xs text-muted-foreground">Chọn</span>}
          </button>)}
        </div>}
        <p className="text-xs font-medium text-muted-foreground">{suggested.length ? "Tìm bệnh khác hoặc đổi lựa chọn" : "Tìm trong danh mục bệnh"}</p>
        <VocabPicker options={options} value={selected ?? ""} onChange={(id) => onSelect(id || null)} placeholder="Tìm và chọn bệnh" aria-label="Bệnh để tạo báo cáo" />
        {vocabulary.isLoading && <p role="status" className="text-xs text-muted-foreground">Đang tải danh mục bệnh…</p>}
        {vocabulary.error && <p role="alert" className="text-xs text-destructive">Chưa tải được danh mục bệnh. Các gợi ý đã có vẫn chọn được.</p>}
        {selected && <p className="flex items-center gap-1 text-xs text-muted-foreground">{candidate ? <><Sparkles className="size-3 text-brand" aria-hidden="true" /> Bệnh thuộc gợi ý dự đoán</> : "Bác sĩ chọn từ danh mục · chưa có điểm dự đoán cho bệnh này"}</p>}
      </div>
      {candidate && <details className="rounded-lg border border-border p-3">
        <summary className="cursor-pointer text-xs font-medium">Cơ sở gợi ý · {candidate.name}</summary>
        <div className="mt-3 space-y-3">
          <ScoreBreakdown c={candidate} hasImages={hasImages} />
          {/* LLM viết mỗi ý một dòng "- ..."; kết quả cũ dạng đoạn văn vẫn hiện thành một mục */}
          {candidate.explanation && <ul className="list-disc space-y-1 pl-4 text-xs leading-relaxed">
            {candidate.explanation.split("\n").map((line) => line.replace(/^\s*[-•*]\s*/, "").trim()).filter(Boolean).map((line, i) => <li key={i}><CitedText text={line} sources={sources} /></li>)}
          </ul>}
          {candidate.evidence && <blockquote className="border-l-2 border-brand/40 pl-3 text-xs leading-relaxed text-muted-foreground">{candidate.evidence.quote}<cite className="mt-1 block not-italic">{candidate.evidence.title} · trang {candidate.evidence.original_page}</cite></blockquote>}
          {candidate.matched.length > 0 && <p className="text-xs"><span className="font-medium text-success">Khớp: </span>{candidate.matched.join(", ")}</p>}
          {candidate.contradicted.length > 0 && <p className="text-xs"><span className="font-medium text-destructive">Lệch: </span>{candidate.contradicted.join(", ")}</p>}
          {/* LLM đã gộp dữ kiện graph còn thiếu vào tối đa 3 ý; chỉ khi không có kết quả LLM mới hiện danh sách graph thô */}
          {(() => { const needed = candidate.additionalInformation?.length ? candidate.additionalInformation : candidate.missing;
            return needed.length > 0 && <div className="text-xs"><p className="font-medium text-warning">Cần bổ sung</p><ul className="mt-1 list-disc space-y-0.5 pl-4">{needed.map((item) => <li key={item}>{item}</li>)}</ul></div>; })()}
        </div>
      </details>}
      <p className="border-t border-border pt-3 text-sm font-medium">{onPredict ? "3. " : ""}Yêu cầu & tạo báo cáo</p>
      <ReportInstructions value={instructions} onChange={onInstructionsChange} disabled={busy} />
      <Button type="button" variant="brand" className="w-full" disabled={busy || !selected} onClick={onGenerate}>
        {generating ? <Loader2 className="animate-spin" /> : <Sparkles />} {generating ? "Đang tạo…" : "Tạo & điền báo cáo"}
      </Button>
    </fieldset>
    {children}
  </section>;
}
