"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ClipboardList, Inbox, Loader2, PanelRightClose, Play, Undo2, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { FACT_TYPE_CONFIG, OriginBadge, PatientJourneyView, describeFactContext, isAbsentFact, UrgencyBadge, useMyFinalizeReports, type ClinicalFact, type ClinicalFactType, type FinalizeReport } from "@/features/doctor";
import { useProfileFinalizeReports } from "@/features/doctor/hooks";
import { FactSources } from "@/features/doctor/components/FactSources";
import { doctorPaths } from "@/features/doctor/routes";
import { CitationButton } from "@/features/citation";
import { FollowupChat, useFollowupChannel } from "@/features/followup";
import { cn, formatDate } from "@/lib/utils";
import { DOCTOR_CANCEL_REASONS, formatClock, formatDateTime, formatShift, shortCode } from "../constants";
import { useAppointmentAction, useDoctorAppointment } from "../hooks";
import type { DoctorAppointmentDetail } from "../types";
import { EncounterFinalizeInline } from "./EncounterFinalizeDialog";
import { ReasonDialog } from "./ReasonDialog";
import { StatusBadge } from "./StatusBadge";

function age(dob: string): string {
  const d = new Date(dob);
  return Number.isNaN(d.getTime()) ? "?" : `${Math.floor((Date.now() - d.getTime()) / (365.25 * 24 * 3600 * 1000))} tuổi`;
}

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3 rounded-xl border border-border bg-card p-4">
      <div>
        <h2 className="font-serif text-base font-bold tracking-tight text-foreground">{title}</h2>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

// nhãn nhỏ bên trái, nội dung mô tả bên phải: đọc như văn bản, không bọc card
function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 sm:grid-cols-[7rem_1fr] sm:gap-4">
      <dt className="pt-0.5 font-mono text-[10px] font-medium uppercase tracking-[0.15em] text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-sm leading-relaxed text-foreground">{children}</dd>
    </div>
  );
}

// cập nhật trạng thái theo vòng đời: Đã hẹn (đặt xong) → (lễ tân check-in) Đã đến → Đang khám → Đã khám (hoặc huỷ / không đến trước khi khám)
function StatusActions({ d }: { d: DoctorAppointmentDetail }) {
  const act = useAppointmentAction(d.id);
  const [cancelling, setCancelling] = useState(false);
  const btn = "h-9 gap-1.5 rounded-xl px-4";
  const spin = act.isPending ? <Loader2 className="size-4 animate-spin" /> : null;
  return (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {d.status === "confirmed" && <span className="text-xs text-muted-foreground">Chờ lễ tân check-in khi bệnh nhân đến</span>}
      {d.status === "checked_in" && (
        <Button variant="brand" size="sm" disabled={act.isPending} onClick={() => act.mutate({ kind: "start" })} className={btn}>
          {spin ?? <Play className="size-4" />} Tiếp nhận khám
        </Button>
      )}
      {d.status === "in_progress" && (
        <Button variant="outline" size="sm" disabled={act.isPending} onClick={() => act.mutate({ kind: "revert-start" })} className={btn}>
          {spin ?? <Undo2 className="size-4" />} Huỷ tiếp nhận
        </Button>
      )}
      {d.status === "confirmed" && (
        <Button variant="ghost" size="sm" onClick={() => setCancelling(true)} className={cn(btn, "text-muted-foreground")}>
          Huỷ lịch
        </Button>
      )}
      {cancelling && <ReasonDialog title="Huỷ lịch" options={DOCTOR_CANCEL_REASONS} onClose={() => setCancelling(false)} onSubmit={(reason) => act.mutate({ kind: "cancel", reason })} />}
    </div>
  );
}

function CaseHeader({ d }: { d: DoctorAppointmentDetail }) {
  const p = d.patient;
  return (
    // dồn về 2 dòng ngang: tên + thông tin hành chính + dị ứng, rồi một dòng mã / trạng thái / ca
    <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl border border-border bg-card px-4 py-2.5">
      <div className="flex min-w-0 items-center gap-3">
        <Link href={doctorPaths.queue} aria-label="Quay lại danh sách trong ca" className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground">
          <ArrowLeft className="size-4" />
        </Link>
        <div className="min-w-0 space-y-0.5">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <h1 className="font-serif text-xl font-bold tracking-tight text-foreground">{p.fullName}</h1>
            <span className="text-sm text-muted-foreground">
              {p.gender === "female" ? "Nữ" : "Nam"} · {age(p.dob)} ({formatDate(p.dob)}){p.phone ? ` · ${p.phone}` : ""}
              {d.episode ? ` · ${d.episode.bodySiteLabel}` : ""}
            </span>
            {p.allergies && (
              <span className="inline-flex items-center gap-1 self-center rounded-md bg-destructive/10 px-2 py-0.5 text-xs font-semibold text-destructive">
                <TriangleAlert className="size-3.5" /> Dị ứng: {p.allergies}
              </span>
            )}
          </div>
          <p className="flex flex-wrap items-center gap-x-2 font-mono text-[11px] text-muted-foreground">
            <span>{shortCode(d.id)}</span>
            <StatusBadge status={d.status} />
            {d.checkedInAt && <span>· Check-in {formatClock(d.checkedInAt)}</span>}
            <span>· {formatShift(d.scheduledAt)}</span>
          </p>
        </div>
      </div>
      <StatusActions d={d} />
    </header>
  );
}

// mô tả lúc đặt lịch + tiền sử: những gì bác sĩ cần đọc trước khi tiếp nhận
function IntakeInfo({ d }: { d: DoctorAppointmentDetail }) {
  const p = d.patient;
  return (
    <Section title="Thông tin tiếp nhận">
      <dl className="space-y-3">
        <div className="space-y-1">
          <dt className="text-xs font-semibold text-foreground">Mô tả ban đầu bệnh nhân nhập</dt>
          <dd className="whitespace-pre-line rounded-lg bg-muted/60 px-3 py-2 text-sm leading-relaxed text-foreground">{d.reason || "Bệnh nhân không nhập mô tả."}</dd>
        </div>
        {p.medicalHistory && (
          <div className="space-y-1">
            <dt className="text-xs font-semibold text-foreground">Tiền sử</dt>
            <dd className="text-sm text-foreground">{p.medicalHistory}</dd>
          </div>
        )}
      </dl>
      <SwapEpisode d={d} />
    </Section>
  );
}

function RecentVisits({ patientId, currentEncounterId }: { patientId: string; currentEncounterId: string | null }) {
  const { data: reports = [], isLoading } = useProfileFinalizeReports(patientId);
  const past = reports.filter((r) => r.encounterId !== currentEncounterId);
  return (
    <Section title="Lịch sử khám gần đây">
      {isLoading ? (
        <Skeleton className="h-16 rounded-lg" />
      ) : past.length === 0 ? (
        <p className="text-sm text-muted-foreground">Chưa có lần khám nào trước đây.</p>
      ) : (
        <ul className="space-y-2">
          {past.map((r: FinalizeReport) => (
            <li key={r.id} className="rounded-lg bg-muted/60 px-3 py-2">
              <div className="flex items-baseline justify-between gap-2 text-[11px] text-muted-foreground">
                <span className="font-mono tabular-nums">{formatDate(r.createdAt)}</span>
                <span className="truncate">{r.doctorName}</span>
              </div>
              <p className="text-sm font-semibold text-foreground">{r.diagnosis}</p>
              {r.notes && <p className="line-clamp-2 text-xs text-muted-foreground">{r.notes}</p>}
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

// phần chính bên phải đổi theo trạng thái: tiếp nhận → form kết luận → kết luận đã chốt
function ExamPanel({ d, report }: { d: DoctorAppointmentDetail; report: FinalizeReport | undefined }) {
  if (d.status === "in_progress" && d.encounterId) {
    return (
      <section className="overflow-hidden rounded-xl border border-border bg-card">
        <div className="border-b border-border px-6 py-4">
          <h2 className="font-serif text-base font-bold tracking-tight text-foreground">Kết quả khám & chỉ định điều trị</h2>
          <p className="text-xs text-muted-foreground">Nhận định, cơ sở nhận định và mô tả là bắt buộc. Phiếu đã lưu không sửa được.</p>
        </div>
        <EncounterFinalizeInline encounterId={d.encounterId} onDone={() => undefined} />
      </section>
    );
  }
  return (
    <Section title="Kết quả khám & chỉ định điều trị">
      {d.status === "done" ? (
        <Conclusion d={d} report={report} />
      ) : (
        <p className="text-sm text-muted-foreground">
          {d.status === "checked_in"
            ? "Bệnh nhân đã check-in. Bấm \"Tiếp nhận khám\" để mở phiếu khám."
            : d.status === "confirmed"
              ? "Chờ lễ tân check-in khi bệnh nhân đến."
              : "Lịch không còn hiệu lực."}
        </p>
      )}
    </Section>
  );
}

// gắn / đổi lịch sang đợt bệnh (từ chat) của cùng hồ sơ: chỉ trước khi bắt đầu khám
function SwapEpisode({ d }: { d: DoctorAppointmentDetail }) {
  const act = useAppointmentAction(d.id);
  const options = d.otherEpisodes.filter((e) => e.bookable);
  if (!["requested", "confirmed", "checked_in"].includes(d.status) || options.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="text-muted-foreground">
        {d.episode ? "Bệnh nhân có vấn đề ở vùng khác, đổi lịch sang:" : "Bệnh nhân từng mô tả trong chat, gắn lịch vào vấn đề:"}
      </span>
      {options.map((e) => (
        <Button key={e.id} size="sm" variant="outline" disabled={act.isPending} onClick={() => act.mutate({ kind: "change", episodeId: e.id })} className="h-8 rounded-lg">
          {e.bodySiteLabel}
        </Button>
      ))}
    </div>
  );
}

function Conclusion({ d, report }: { d: DoctorAppointmentDetail; report: FinalizeReport | undefined }) {
  if (!report) {
    return <p className="text-sm text-muted-foreground">{d.status === "in_progress" ? "Đang khám, chưa chốt kết luận." : "Chưa có kết luận của bác sĩ."}</p>;
  }
  const a = report.snapshot?.assessment;
  return (
    <div className="space-y-4 border-l-2 border-brand/40 pl-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-lg font-semibold text-foreground">{report.diagnosis}</p>
        {a?.urgency && <UrgencyBadge urgency={a.urgency} />}
      </div>
      <p className="-mt-2 text-xs text-muted-foreground">
        Chốt {formatDateTime(report.createdAt)}
        {report.doctorName ? ` · ${report.doctorName}` : ""}
        {report.isReferenceCase ? " · ca tham khảo" : ""}
      </p>
      <dl className="space-y-3">
        {a?.reasoning && <Field label="Cơ sở"><span className="whitespace-pre-line">{a.reasoning}</span></Field>}
        {a?.description && <Field label="Mô tả"><span className="whitespace-pre-line">{a.description}</span></Field>}
        {a && a.instructions.length > 0 && (
          <Field label="Dặn dò">
            <ul className="list-disc space-y-0.5 pl-5">
              {a.instructions.map((i, idx) => (
                <li key={idx}>{i}</li>
              ))}
            </ul>
          </Field>
        )}
        {report.notes && <Field label="Ghi chú"><span className="whitespace-pre-line text-muted-foreground">{report.notes}</span></Field>}
        {report.images.length > 0 && (
          <Field label="Ảnh">
            <div className="flex flex-wrap gap-3">
              {report.images.map((img) => (
                <figure key={img.id} className="w-24 space-y-1">
                  {img.file.url && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={img.file.url} alt={img.file.fileName} className="size-24 rounded-lg object-cover" />
                  )}
                  {img.confirmedLabel && <figcaption className="truncate text-[11px] text-muted-foreground">{img.confirmedLabel}</figcaption>}
                </figure>
              ))}
            </div>
          </Field>
        )}
      </dl>
    </div>
  );
}

function FactRows({ facts }: { facts: ClinicalFact[] }) {
  if (facts.length === 0) return <p className="text-sm text-muted-foreground">Chưa có dữ kiện nào cho ca này.</p>;
  const groups = new Map<ClinicalFactType, ClinicalFact[]>();
  for (const f of facts) groups.set(f.factType, [...(groups.get(f.factType) ?? []), f]);
  return (
    <div className="space-y-5">
      {[...groups].map(([type, items]) => {
        const cfg = FACT_TYPE_CONFIG[type];
        return (
          <div key={type} className="space-y-1">
            <h3 className="font-mono text-[10px] font-medium uppercase tracking-[0.15em] text-brand">
              {cfg?.label ?? type} <span className="text-muted-foreground">{items.length}</span>
            </h3>
            <ul className="divide-y divide-border">
              {items.map((f) => {
                const sources = f.sourceMessages ?? [];
                return (
                  <li key={f.id} className="py-2.5">
                    <div className="flex items-baseline justify-between gap-3">
                      <p className="text-sm text-foreground">
                        <span className="font-medium">{isAbsentFact(f) ? "Không có " : ""}{f.templateLabel}</span>
                        {f.detail && <span className="text-muted-foreground">: {f.detail}</span>}
                        {describeFactContext(f) && <span className="ml-2 text-xs text-muted-foreground">({describeFactContext(f)})</span>}
                        {f.origin === "image" && <OriginBadge origin="ai_inferred" className="ml-2" />}
                      </p>
                      <span className={cn("shrink-0 text-[11px]", f.verifiedAt ? "font-medium text-success" : "text-muted-foreground")}>
                        {f.verifiedAt ? "Đã xác nhận" : "Chưa xác nhận"}
                      </span>
                    </div>
                    {sources.length > 0 && (
                      <details className="mt-1 text-xs">
                        <summary className="w-fit cursor-pointer text-muted-foreground transition-colors hover:text-foreground">Tin nhắn gốc ({sources.length})</summary>
                        <div className="mt-2">
                          <FactSources sources={sources} compact />
                        </div>
                      </details>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

// bằng chứng từ tool tra cứu là JSON thô (có khi bị cắt giữa chừng nên không parse được): lấy mục sách + trang bằng regex
function evidenceLabel(text: string): string {
  if (!text.trim().startsWith("{")) return text;
  const pick = (key: string) => new RegExp(`"${key}"\\s*:\\s*"([^"]*)"`).exec(text)?.[1];
  const label = [pick("section") ?? pick("title"), pick("pages")].filter(Boolean).join(" · ");
  return label || `${text.slice(0, 120)}…`;
}

// dữ kiện AI trích từ mô tả lúc đặt lịch (lời kể chưa xác minh); được điền sẵn vào form kết luận
function IntakeFacts({ d }: { d: DoctorAppointmentDetail }) {
  if (!d.reason) return null;
  return (
    <Section title="Dữ kiện từ mô tả đặt lịch" hint={d.intakeDisclaimer || "AI trích từ lời kể của bệnh nhân, không phải chẩn đoán y khoa."}>
      {d.intakeFacts.length === 0 ? (
        <p className="text-sm text-muted-foreground">AI chưa trích được dữ kiện (đang xử lý hoặc mô tả không có thông tin lâm sàng).</p>
      ) : (
        <ul className="divide-y divide-border">
          {d.intakeFacts.map((f, i) => (
            <li key={i} className="flex items-baseline gap-3 py-2 text-sm">
              <span className="w-20 shrink-0 font-mono text-[10px] uppercase tracking-[0.15em] text-brand">
                {FACT_TYPE_CONFIG[f.factType as ClinicalFactType]?.label ?? f.factType}
              </span>
              <span className="text-foreground">
                <span className="font-medium">{f.templateLabel}</span>
                {f.detail && <span className="text-muted-foreground">: {f.detail}</span>}
                {(f.siteText || f.onsetText) && (
                  <span className="ml-2 text-xs text-muted-foreground">({[f.siteText, f.onsetText].filter(Boolean).join(" · ")})</span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function AiSuggestions({ d }: { d: DoctorAppointmentDetail }) {
  const ep = d.episode;
  if (!ep) return null;
  return (
    <Section title="Gợi ý của AI" hint={ep.disclaimer || "Chỉ là gợi ý hỗ trợ, không phải chẩn đoán y khoa."}>
      {ep.hypotheses.length === 0 ? (
        <p className="text-sm text-muted-foreground">Chưa có gợi ý.</p>
      ) : (
        <ol className="divide-y divide-border">
          {ep.hypotheses.map((h) => (
            <li key={h.rank} className="space-y-1 py-3 first:pt-0">
              <div className="flex items-baseline justify-between gap-3">
                <p className="text-sm font-medium text-foreground">
                  {h.rank}. {h.disease}
                  <span className="ml-2 font-normal text-muted-foreground">{h.diagnosisLabel}</span>
                </p>
                <span className="shrink-0 text-xs text-muted-foreground">độ tin cậy {h.confidence}</span>
              </div>
              {h.evidence.length > 0 && (
                <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
                  {h.evidence.map((e, i) => (
                    <li key={i}>
                      <CitationButton label={evidenceLabel(e.text)} citation={e.ref} />
                    </li>
                  ))}
                </ul>
              )}
              {h.missing.length > 0 && <p className="text-xs text-muted-foreground">Còn thiếu: {h.missing.join("; ")}</p>}
            </li>
          ))}
        </ol>
      )}
      {ep.imagePredictions.length > 0 && (
        <div className="grid gap-3 pt-2 sm:grid-cols-2">
          {ep.imagePredictions.map((p) => (
            <div key={p.fileId} className="flex items-center gap-3 text-xs">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {p.url && <img src={p.url} alt={p.fileName} className="size-16 rounded-lg object-cover" />}
              <span className="text-muted-foreground">{p.topK.slice(0, 3).map((t) => `${t.labelName} ${Math.round(t.score * 100)}%`).join(" · ")}</span>
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}

type Tab = "intake" | "intakeFacts" | "ai" | "facts" | "history" | "graph" | "chat";

const EXAM_MIN = 360;
const EXAM_MAX = 960;
const EXAM_DEFAULT = 500;
const clampExam = (w: number) => Math.min(EXAM_MAX, Math.max(EXAM_MIN, Math.round(w)));

export function AppointmentDetailPage({ appointmentId }: { appointmentId: string }) {
  const { data: d, isLoading, isError } = useDoctorAppointment(appointmentId);
  const [tab, setTab] = useState<Tab>("intake");
  const [examCollapsed, setExamCollapsed] = useState(false);
  const [examWidth, setExamWidth] = useState(EXAM_DEFAULT);
  const examRef = useRef<HTMLDivElement>(null);

  // kéo thanh chia: bề rộng = mép phải của cột kết quả trừ vị trí chuột (cột không sát mép màn hình vì khung có lề)
  const startResize = (e: React.PointerEvent<HTMLElement>) => {
    const right = examRef.current?.getBoundingClientRect().right;
    if (right === undefined) return;
    e.preventDefault();
    const move = (ev: PointerEvent) => setExamWidth(clampExam(right - ev.clientX));
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      document.body.style.removeProperty("user-select");
    };
    document.body.style.userSelect = "none";
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
  };
  const { data: channel } = useFollowupChannel(d?.encounterId ?? null);
  const { data: reports = [] } = useMyFinalizeReports("");
  const report = d?.encounterId ? reports.find((r) => r.encounterId === d.encounterId) : undefined;

  if (isLoading)
    return (
      <div className="mx-auto max-w-6xl space-y-4">
        <Skeleton className="h-10 w-72 rounded" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  if (isError || !d)
    return (
      <div className="flex flex-col items-center py-20 text-center text-muted-foreground">
        <Inbox className="mb-2 size-8 opacity-30" />
        <p className="text-sm">Không tìm thấy ca khám.</p>
      </div>
    );

  const facts = [...(d.episode?.facts ?? []), ...d.longTermFacts];
  // mỗi mục một tab; mục không có dữ liệu nguồn (lịch không có mô tả / chưa gắn đợt bệnh) thì ẩn tab
  const tabs: { id: Tab; label: string; show: boolean }[] = [
    { id: "intake", label: "Tiếp nhận", show: true },
    { id: "intakeFacts", label: "AI trích", show: !!d.reason },
    { id: "ai", label: "Gợi ý AI", show: !!d.episode },
    { id: "facts", label: `Dữ kiện ${facts.length}`, show: true },
    { id: "history", label: "Lịch sử", show: true },
    { id: "graph", label: "Đồ thị", show: true },
    { id: "chat", label: "Trao đổi", show: true },
  ];

  return (
    // vừa một màn hình (trừ py-6 của khung): mỗi cột cuộn riêng thay vì cả trang kéo dài
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-3 lg:h-[calc(100dvh-3rem)]">
      <CaseHeader d={d} />
      <div className="flex min-h-0 flex-1 flex-col gap-4 lg:flex-row lg:gap-0">
        <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3">
          <div role="tablist" aria-label="Thông tin ca khám" className="flex shrink-0 flex-wrap gap-x-3.5 border-b border-border">
            {tabs.filter((t) => t.show).map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
                className={cn(
                  "-mb-px whitespace-nowrap border-b-2 px-0.5 py-2 text-xs font-medium transition-colors",
                  tab === t.id ? "border-brand text-brand" : "border-transparent text-muted-foreground hover:text-foreground"
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
          <div role="tabpanel" className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-1">
            {tab === "intake" && <IntakeInfo d={d} />}
            {tab === "intakeFacts" && <IntakeFacts d={d} />}
            {tab === "ai" && <AiSuggestions d={d} />}
            {tab === "facts" && (
              <Section title="Dữ kiện của bệnh nhân" hint="Gồm dữ kiện của đợt bệnh và dữ kiện dài hạn trong hồ sơ.">
                <FactRows facts={facts} />
              </Section>
            )}
            {tab === "history" && <RecentVisits patientId={d.patient.id} currentEncounterId={d.encounterId} />}
            {tab === "graph" && (
              <div className="min-h-[32rem] flex-1 overflow-hidden rounded-xl border border-border bg-card">
                <PatientJourneyView patientId={d.patient.id} />
              </div>
            )}
            {tab === "chat" &&
              (channel ? (
                <div className="flex min-h-[28rem] flex-1 flex-col overflow-hidden rounded-xl border border-border bg-card">
                  <FollowupChat key={channel.conversationId} channel={channel} role="doctor" />
                </div>
              ) : (
                <Section title="Trao đổi với bệnh nhân">
                  <p className="text-sm text-muted-foreground">Kênh trao đổi mở khi bác sĩ bắt đầu khám.</p>
                </Section>
              ))}
          </div>
        </div>
        {examCollapsed ? (
          <button
            type="button"
            onClick={() => setExamCollapsed(false)}
            aria-label="Mở kết quả khám"
            className="flex shrink-0 items-center justify-center gap-2 rounded-xl border border-border bg-card px-3 py-2 text-xs font-medium text-muted-foreground transition-colors hover:text-brand lg:ml-4 lg:w-11 lg:flex-col lg:py-4"
          >
            <ClipboardList className="size-4" />
            <span className="lg:[writing-mode:vertical-rl]">Kết quả khám & chỉ định</span>
          </button>
        ) : (
          <>
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Kéo để đổi bề rộng kết quả khám"
              aria-valuemin={EXAM_MIN}
              aria-valuemax={EXAM_MAX}
              aria-valuenow={examWidth}
              tabIndex={0}
              onPointerDown={startResize}
              onKeyDown={(e) => {
                if (e.key === "ArrowLeft") setExamWidth((w) => clampExam(w + 32));
                if (e.key === "ArrowRight") setExamWidth((w) => clampExam(w - 32));
              }}
              onDoubleClick={() => setExamWidth(EXAM_DEFAULT)}
              className="group hidden w-4 shrink-0 cursor-col-resize items-center justify-center outline-none lg:flex"
            >
              <span className="h-12 w-1 rounded-full bg-border transition-colors group-hover:bg-brand group-focus-visible:bg-brand" />
            </div>
            <div
              ref={examRef}
              style={{ "--exam-w": `${examWidth}px` } as React.CSSProperties}
              className="relative min-h-0 shrink-0 overflow-y-auto pr-1 lg:w-[var(--exam-w)]"
            >
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setExamCollapsed(true)}
                aria-label="Thu gọn kết quả khám"
                className="absolute right-3 top-3 z-10 size-8 p-0 text-muted-foreground"
              >
                <PanelRightClose className="size-4" />
              </Button>
              <ExamPanel d={d} report={report} />
            </div>
          </>
        )}
      </div>
    </div>
  );
}
