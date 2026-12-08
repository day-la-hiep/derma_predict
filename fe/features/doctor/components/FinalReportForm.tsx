"use client";

import { CitationButton } from "@/features/citation";
import { useState } from "react";
import { ChevronDown, RotateCcw, Sparkles, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Hint } from "@/components/ui/hint";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { FACT_TYPE_CONFIG, URGENCY_CONFIG, URGENCY_ORDER } from "../constants";
import { describeFactContext, isAbsentFact } from "../factContext";
import type { FactDraft, FinalizeInput, PatientProfile, ReportSections, ReportSourceLinks } from "../types";
import { FactSources } from "./FactSources";
import { OriginBadge } from "./FinalReportBadges";
import { newReportSections, serializeReportSections } from "../report";

export const EMPTY_FINALIZE: FinalizeInput = {
  diagnosis: "",
  notes: "",
  isReferenceCase: false,
  reasoning: "",
  description: "",
  urgency: "monitor",
  instructions: [""],
  facts: [],
  images: [],
};

/** Ba trường bắt buộc của kết luận: nhận định, cơ sở nhận định, mô tả của bác sĩ */
export function isFinalizeComplete(v: FinalizeInput): boolean {
  return Boolean(v.diagnosis.trim() && v.reasoning.trim() && v.description.trim()
    && (!v.reportSections || v.reportSections.examination.trim()));
}

function Label({ children, hint, required }: { children: React.ReactNode; hint?: string; required?: boolean }) {
  const text = (
    <span className="text-xs font-semibold text-foreground">
      {children}
      {required && <span className="ml-0.5 text-destructive" aria-hidden="true">*</span>}
    </span>
  );
  return hint ? (
    <Hint side="top" content={hint}>
      <span className="w-fit">{text}</span>
    </Hint>
  ) : (
    text
  );
}

// dữ kiện AI ghi nhận: chỉ xem, giữ nguyên hoặc bỏ (bỏ rồi vẫn khôi phục được trước khi lưu)
function FactRow({ fact, onToggle }: { fact: FactDraft; onToggle: () => void }) {
  const [showSources, setShowSources] = useState(false);
  const removed = Boolean(fact.removed);
  return (
    <li className={cn("space-y-1.5 py-3 transition-opacity", removed && "opacity-50")}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className={cn("text-sm text-foreground", removed && "line-through")}>
            <span className="font-medium">{isAbsentFact(fact) ? "Không có " : ""}{fact.label}</span>
            <span className="ml-2 text-xs text-muted-foreground">{FACT_TYPE_CONFIG[fact.factType]?.label ?? fact.factType}</span>
            {fact.original?.origin === "ai_inferred" && <OriginBadge origin="ai_inferred" className="ml-2" />}
          </p>
          {fact.detail && <p className="text-xs text-muted-foreground">{fact.detail}</p>}
          {describeFactContext(fact) && <p className="text-xs text-muted-foreground">{describeFactContext(fact)}</p>}
        </div>
        <Button
          type="button"
          variant="ghost"
          size="xs"
          onClick={onToggle}
          className="shrink-0 gap-1 text-muted-foreground hover:text-foreground"
          aria-label={removed ? "Giữ lại dữ kiện" : "Bỏ dữ kiện"}
        >
          {removed ? <RotateCcw className="size-3.5" /> : <X className="size-3.5" />}
          {removed ? "Giữ lại" : "Bỏ"}
        </Button>
      </div>
      {fact.sources.length > 0 && (
        <button
          type="button"
          onClick={() => setShowSources((v) => !v)}
          className="flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
        >
          Nguồn ({fact.sources.length})
          <ChevronDown className={cn("size-3 transition-transform", showSources && "rotate-180")} />
        </button>
      )}
      {showSources && <FactSources sources={fact.sources} compact />}
    </li>
  );
}

function ReportSection({ number, title, children }: { number: number; title: string; children: React.ReactNode }) {
  return <section className="space-y-3 border-b border-border pb-5 last:border-b-0">
    <h3 className="font-serif text-base font-semibold text-foreground"><span className="mr-2 font-mono text-xs text-brand">{number}.</span>{title}</h3>
    {children}
  </section>;
}

/** Mỗi mục chỉ sửa một lần; notes và description được ghép từ chính các mục đang hiển thị. */
export function FinalReportForm({ value, onChange, patient, reason = "", diagnosisCode, readonlySource = false, sourceLinks, aiSuggestions }: {
  value: FinalizeInput; onChange: (v: FinalizeInput) => void; patient: PatientProfile; reason?: string; diagnosisCode?: React.ReactNode; readonlySource?: boolean;
  sourceLinks?: ReportSourceLinks;
  aiSuggestions?: Pick<FinalizeInput, "diagnosis" | "reasoning" | "reportSections">;
}) {
  const initialSections = newReportSections(patient, reason);
  const longTerm = value.facts.filter((fact) => !fact.removed && ["history", "allergy", "medication"].includes(fact.factType));
  initialSections.history = [...new Set([initialSections.history, ...longTerm.map((fact) =>
    `${FACT_TYPE_CONFIG[fact.factType]?.label ?? fact.factType}: ${fact.label}${fact.detail ? ` · ${fact.detail}` : ""}`)
  ].filter(Boolean))].join("\n");
  const sections = value.reportSections ?? initialSections;
  const update = (patch: Partial<FinalizeInput>, sectionPatch: Partial<ReportSections> = {}) => {
    const next = { ...value, ...patch };
    const reportSections = { ...sections, ...sectionPatch };
    onChange({ ...next, reportSections, ...serializeReportSections(reportSections, next.diagnosis, next.reasoning) });
  };
  const aiBadge = (suggestion: string | undefined, current: string) => {
    if (!suggestion?.trim()) return null;
    const edited = suggestion !== current;
    return <span className="ml-2 inline-flex items-center gap-1 rounded-full border border-brand/30 bg-brand-tint px-1.5 py-0.5 text-[10px] font-medium text-brand-tint-foreground"
      title={edited ? "Nội dung AI gợi ý đã được bác sĩ chỉnh sửa." : "Nội dung do AI gợi ý, bác sĩ cần kiểm tra trước khi lưu."}>
      <Sparkles className="size-3" aria-hidden="true" />{edited ? "AI · đã sửa" : "AI"}
    </span>;
  };
  const sources = (key: keyof ReportSourceLinks) => sourceLinks?.[key]?.length ? (
    <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground" aria-label="Nguồn tham khảo">
      <span>Nguồn đối chiếu:</span>{sourceLinks[key]!.map((link) => <CitationButton key={link.label} label={link.label} citation={link.citation} />)}
      <span>· không đưa vào nội dung báo cáo</span>
    </div>
  ) : null;
  const field = (key: keyof ReportSections, label: string, required = false) => readonlySource && ["course", "history", "examination", "performedTests"].includes(key) ? (
    <div className="space-y-1.5"><p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="whitespace-pre-line rounded-lg bg-muted/40 px-3 py-2.5 text-sm text-foreground">{sections[key] || "Chưa ghi nhận trong phần thăm khám."}</p></div>
  ) : (
    <div className="space-y-1.5"><label className="block space-y-1.5 text-xs font-medium text-muted-foreground">
      <span className="flex items-center">{label}{required && <span className="ml-1 text-destructive">*</span>}{aiBadge(["suggestedTests", "summary", "stage", "complications", "differential", "localTreatment", "systemicTreatment", "surgicalTreatment", "followUp", "prognosis", "prevention"].includes(key) ? aiSuggestions?.reportSections?.[key] : undefined, sections[key])}</span>
      <Textarea aria-label={label} aria-required={required} rows={key === "examination" ? 5 : 3}
        value={sections[key]} onChange={(event) => update({}, { [key]: event.target.value })} className="min-h-24 px-4 py-3 text-sm leading-7 text-foreground" />
    </label>{sources(key)}</div>
  );
  const kept = value.facts.filter((fact) => !fact.removed).length;
  return <div className="space-y-5">
    <p className="text-xs text-muted-foreground">Các mục lấy từ thông tin tiếp nhận và thăm khám được điền sẵn. Bác sĩ chỉ hoàn thiện các mục kết luận; nội dung AI sinh vẫn cần kiểm tra trước khi lưu.</p>
    <ReportSection number={1} title="Hành chính">
      <p className="whitespace-pre-line text-sm text-foreground">{sections.administration || patient.fullName}</p>
    </ReportSection>
    <ReportSection number={2} title="Lý do đến khám">
      <p className="whitespace-pre-line text-sm text-foreground">{sections.chiefComplaint || "Chưa có mô tả trong lịch hẹn."}</p>
    </ReportSection>
    <ReportSection number={3} title="Quá trình bệnh lý">{field("course", "Diễn biến, điều trị đã dùng và đáp ứng")}</ReportSection>
    <ReportSection number={4} title="Tiền sử">{field("history", "Tiền sử, dị ứng và thuốc")}</ReportSection>
    <ReportSection number={5} title="Thăm khám hiện tại">
      {field("examination", "Mô tả khám và dấu hiệu ghi nhận", true)}
    </ReportSection>
    <ReportSection number={6} title="Cận lâm sàng">
      {field("performedTests", "Xét nghiệm đã thực hiện và kết quả")}
      {field("suggestedTests", "Xét nghiệm đề nghị")}
    </ReportSection>
    <ReportSection number={7} title="Tóm tắt – biện luận – chẩn đoán">
      {field("summary", "Tóm tắt bệnh án")}
      <div className="space-y-1.5"><label className="block space-y-1.5 text-xs font-medium text-muted-foreground">
        <span className="flex items-center">Biện luận / cơ sở nhận định <span className="ml-1 text-destructive">*</span>{aiBadge(aiSuggestions?.reasoning, value.reasoning)}</span>
        <Textarea aria-label="Biện luận / cơ sở nhận định" aria-required rows={4} value={value.reasoning}
          onChange={(event) => update({ reasoning: event.target.value })} className="min-h-40 px-4 py-3 text-sm leading-7 text-foreground" />
      </label>{sources("reasoning")}</div>
      <label className="block space-y-1.5 text-xs font-medium text-muted-foreground">
        <span className="flex items-center">Chẩn đoán <span className="ml-1 text-destructive">*</span>{aiBadge(aiSuggestions?.diagnosis, value.diagnosis)}</span>
        <Input aria-label="Chẩn đoán" aria-required value={value.diagnosis} onChange={(event) => update({ diagnosis: event.target.value })} />
      </label>
      {diagnosisCode}
      {field("stage", "Giai đoạn")}{field("complications", "Biến chứng")}{field("differential", "Chẩn đoán phân biệt")}
      <div className="space-y-1.5">
        <Label>Mức khẩn cấp</Label>
        <div className="grid grid-cols-3 gap-1 rounded-xl bg-muted p-1" role="radiogroup" aria-label="Mức khẩn cấp">
          {URGENCY_ORDER.map((urgency) => <Hint key={urgency} content={URGENCY_CONFIG[urgency].hint}>
            <button type="button" role="radio" aria-checked={value.urgency === urgency} onClick={() => update({ urgency })}
              className={cn("rounded-lg px-2 py-1.5 text-xs font-medium", value.urgency === urgency ? "bg-card text-foreground shadow-sm" : "text-muted-foreground")}>{URGENCY_CONFIG[urgency].label}</button>
          </Hint>)}
        </div>
      </div>
    </ReportSection>
    <ReportSection number={8} title="Điều trị">
      {field("localTreatment", "Điều trị tại chỗ")}{field("systemicTreatment", "Điều trị toàn thân")}
      {field("surgicalTreatment", "Can thiệp / ngoại khoa")}{field("followUp", "Theo dõi, dặn dò và tái khám")}
    </ReportSection>
    <ReportSection number={9} title="Tiên lượng">{field("prognosis", "Nhận định tiên lượng")}</ReportSection>
    <ReportSection number={10} title="Phòng bệnh">{field("prevention", "Hướng dẫn phòng bệnh")}</ReportSection>
    {sections.references && <section className="space-y-1.5"><h3 className="text-xs font-semibold">Tài liệu tham khảo</h3><p className="whitespace-pre-line text-xs text-muted-foreground">{sections.references}</p></section>}
    <p className="text-xs text-muted-foreground">{sections.disclaimer}</p>
    {!readonlySource && (
    <details className="rounded-lg border border-border p-3">
      <summary className="cursor-pointer text-xs font-semibold">Dữ kiện nguồn được đưa vào báo cáo ({kept}/{value.facts.length})</summary>
      <p className="mt-2 text-xs text-muted-foreground">Bỏ dữ kiện chỉ loại khỏi báo cáo này; không xoá dữ liệu hồ sơ cũ.</p>
      {value.facts.length === 0 ? <p className="mt-2 text-xs text-muted-foreground">Không có dữ kiện nguồn. Dữ kiện khám được trích từ phần mô tả khi lưu.</p> :
        <ul className="mt-2 divide-y divide-border">{value.facts.map((fact, index) => <FactRow key={fact.key || `fact-${index}`} fact={fact}
          onToggle={() => update({ facts: value.facts.map((item, row) => row === index ? { ...item, removed: !item.removed } : item) })} />)}</ul>}
    </details>
    )}
  </div>;
}
