"use client";

import { ClipboardList, History, Printer, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Hint } from "@/components/ui/hint";
import { useProfileFinalReports } from "../hooks";
import type { FinalReportItem, PatientProfile } from "../types";
import { FinalReportCard, ReferenceBadge, formatDate } from "./FinalReportCard";
import { UrgencyBadge } from "./FinalReportBadges";

function SectionTitle({ children }: { children: React.ReactNode }) {
  return (
    <h4 className="mb-2 font-mono text-[10px] font-medium uppercase tracking-[0.15em] text-brand">{children}</h4>
  );
}

// notes được ghép từ 10 mục của form kết luận (serializeReportSections); phiếu cũ không theo cấu trúc này thì trả []
function parseReportSections(notes: string): { number: number; title: string; body: string }[] {
  const sections: { number: number; title: string; body: string }[] = [];
  for (const block of notes.split(/\n{2,}/)) {
    const match = block.match(/^(\d{1,2})\. ([^\n]+)\n?([\s\S]*)$/);
    const last = sections.at(-1);
    if (match) sections.push({ number: Number(match[1]), title: match[2], body: match[3] });
    else if (last) last.body = `${last.body}\n\n${block}`;
  }
  return sections.some((section) => section.number === 10) ? sections : [];
}

function ReportImages({ report }: { report: FinalReportItem }) {
  if (!report.images?.length) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {report.images.map((img) => (
        <div key={img.id} className="space-y-1">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={img.file.url ?? ""} alt={img.file.fileName} className="size-24 rounded-lg object-cover" />
          {img.confirmedLabel && <p className="text-[10px] text-muted-foreground">{img.confirmedLabel}</p>}
        </div>
      ))}
    </div>
  );
}

function StructuredReport({ report, sections }: { report: FinalReportItem; sections: ReturnType<typeof parseReportSections> }) {
  const snap = report.snapshot;
  const numbered = sections.filter((section) => section.number <= 10);
  // phần sau mục 10 (tài liệu tham khảo, lưu ý AI) nằm chung khối cuối khi ghép notes
  const [tenth, ...tail] = (numbered.at(-1)?.body ?? "").split(/\n{2,}/);
  return (
    <div className="space-y-5">
      {numbered.map((section) => {
        const body = section.number === 10 ? tenth : section.number === 7
          ? section.body.split("\n").filter((line) => line.trim() !== report.diagnosis.trim()).join("\n")
          : section.body;
        return (
          <section key={section.number} className="space-y-3 border-b border-border pb-5">
            <h3 className="font-serif text-base font-semibold text-foreground">
              <span className="mr-2 font-mono text-xs text-brand">{section.number}.</span>{section.title}
            </h3>
            {section.number === 7 && (
              <div className="flex items-start justify-between gap-3 rounded-xl border border-border bg-card/60 p-3">
                <p className="text-sm text-foreground"><span className="text-muted-foreground">Chẩn đoán: </span><span className="font-semibold">{report.diagnosis}</span></p>
                {snap && <UrgencyBadge urgency={snap.assessment.urgency} />}
              </div>
            )}
            <p className="whitespace-pre-line text-sm leading-relaxed text-foreground">{body.trim() || "Chưa ghi nhận"}</p>
            {section.number === 5 && <ReportImages report={report} />}
          </section>
        );
      })}
      {tail.length > 0 && <p className="whitespace-pre-line text-xs text-muted-foreground">{tail.join("\n\n")}</p>}
    </div>
  );
}

// phiếu ghi trước khi có form 10 mục: giữ cách hiển thị nhận định + ghi chú
function LegacyReport({ report }: { report: FinalReportItem }) {
  const snap = report.snapshot;
  return (
    <div className="space-y-6">
      <section>
        <SectionTitle>Nhận định của bác sĩ</SectionTitle>
        <div className="space-y-2 rounded-xl border border-border bg-card/60 p-4">
          <div className="flex items-start justify-between gap-3">
            <p className="text-base font-semibold text-foreground">{report.diagnosis}</p>
            {snap && <UrgencyBadge urgency={snap.assessment.urgency} />}
          </div>
          {snap?.assessment.reasoning && (
            <p className="whitespace-pre-line text-sm leading-relaxed text-muted-foreground">{snap.assessment.reasoning}</p>
          )}
          {snap?.assessment.description && (
            <p className="whitespace-pre-line text-sm leading-relaxed text-foreground">
              <span className="text-muted-foreground">Mô tả: </span>
              {snap.assessment.description}
            </p>
          )}
        </div>
      </section>
      {report.notes && (
        <section>
          <SectionTitle>Ghi chú</SectionTitle>
          <p className="whitespace-pre-line rounded-xl border border-border p-4 text-sm leading-relaxed text-foreground">{report.notes}</p>
        </section>
      )}
      {!!report.images?.length && (
        <section>
          <SectionTitle>Ảnh bệnh đã lưu</SectionTitle>
          <div className="rounded-xl border border-border p-4"><ReportImages report={report} /></div>
        </section>
      )}
      {!!snap?.assessment.instructions.length && (
        <section>
          <SectionTitle>Dặn dò bệnh nhân</SectionTitle>
          <ul className="space-y-1.5 rounded-xl border border-border p-4 text-sm text-foreground">
            {snap.assessment.instructions.map((ins, i) => (
              <li key={i} className="flex gap-2"><span className="text-muted-foreground">•</span>{ins}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function OtherReports({ report }: { report: FinalReportItem }) {
  const { data: history, isLoading } = useProfileFinalReports(report.patient.id);
  const others = (history ?? []).filter((r) => r.id !== report.id);
  return (
    <section className="print:hidden">
      <SectionTitle>
        <Hint side="right" content="Toàn bộ báo cáo kết luận khác của bệnh nhân này, kể cả do bác sĩ khác ghi.">
          <span className="inline-flex w-fit items-center gap-1.5">
            <History className="size-3" /> Các lần khám khác <span>{others.length}</span>
          </span>
        </Hint>
      </SectionTitle>
      {isLoading ? (
        <p className="text-xs text-muted-foreground">Đang tải…</p>
      ) : others.length === 0 ? (
        <p className="text-xs text-muted-foreground">Chưa có lần khám nào khác</p>
      ) : (
        <ul className="space-y-2">{others.map((r) => <FinalReportCard key={r.id} report={r} />)}</ul>
      )}
    </section>
  );
}

export function FinalReportDetail({ report }: { report: FinalReportItem | null }) {
  if (!report) {
    return (
      <div className="flex h-full items-center justify-center rounded-2xl border border-border text-muted-foreground">
        <div className="text-center">
          <ClipboardList className="mx-auto mb-3 size-10 opacity-30" />
          <p className="text-sm">Chọn một phiếu</p>
        </div>
      </div>
    );
  }

  // hiển thị theo bản chụp lúc chốt; phiếu cũ không có snapshot thì dùng hồ sơ hiện tại
  const patient: Omit<PatientProfile, "id"> = report.snapshot?.patientProfile ?? report.patient;
  const sections = parseReportSections(report.notes ?? "");
  const finalizedAt = new Date(report.createdAt);

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-card/40 print:h-auto print:overflow-visible print:border-0">
      <header className="space-y-3 border-b border-border px-6 py-5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="font-mono text-[10px] uppercase tracking-widest text-brand">Phiếu kết luận</p>
            <h2 className="mt-1 font-serif text-xl font-semibold text-foreground">Báo cáo khám & điều trị</h2>
          </div>
          <div className="flex shrink-0 gap-2 print:hidden">
            <Hint side="bottom" content="In phiếu hoặc lưu thành PDF bằng hộp thoại in của trình duyệt.">
              <Button variant="outline" size="sm" onClick={() => window.print()} className="gap-1.5">
                <Printer className="size-3.5" /> Xuất PDF
              </Button>
            </Hint>

          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {patient.allergies && (
            <span className="inline-flex items-center gap-1 text-xs font-medium text-warning">
              <TriangleAlert className="size-3" /> Dị ứng: {patient.allergies}
            </span>
          )}
          {report.isReferenceCase && <ReferenceBadge className="text-[10px]" />}
        </div>
        <p className="text-xs text-muted-foreground">
          Chốt {formatDate(report.createdAt)}{" "}
          {finalizedAt.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })} · {report.doctorName ?? "Bác sĩ"}
          {!report.consultationSessionId && " · Khám trực tiếp"}
        </p>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5 print:overflow-visible">
        <div className="space-y-6">
          {sections.length ? <StructuredReport report={report} sections={sections} /> : <LegacyReport report={report} />}
          <OtherReports report={report} />
        </div>
      </div>
    </div>
  );
}
