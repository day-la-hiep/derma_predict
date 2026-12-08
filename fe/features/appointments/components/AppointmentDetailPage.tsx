"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, ClipboardList, ImagePlus, LockKeyhole, Loader2, Plus, Sparkles, TriangleAlert, Undo2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { FinalReportDetail, type FinalReportItem } from "@/features/doctor";
import { useProfileFinalReports } from "@/features/doctor/hooks";
import { doctorPaths } from "@/features/doctor/routes";
import { CitedText, DISCLAIMER, deriveExamSections, generateDiagnosisReport, newDiagnosisInput, predictDiagnosis, summarizeDiagnosisInput, toExamReport, useVocabulary, type DiagnosisInput, type DiagnosisPhoto, type ExamReportDraft } from "@/features/diagnosis";
import { cn, formatDate } from "@/lib/utils";
import { DOCTOR_CANCEL_REASONS, formatClock, formatDateTime, formatShift, shortCode } from "../constants";
import { useAppointmentAction, useDoctorAppointment } from "../hooks";
import type { DoctorAppointmentDetail } from "../types";
import { ClinicalExamFields } from "./ClinicalExamFields";
import { EncounterFinalizeInline } from "./EncounterFinalizeDialog";
import { ReasonDialog } from "./ReasonDialog";
import { StatusBadge } from "./StatusBadge";

function patientAge(dob: string): string {
  const birth = new Date(dob);
  if (!dob || Number.isNaN(birth.getTime())) return "";
  const now = new Date();
  return String(now.getFullYear() - birth.getFullYear() - (now.getMonth() < birth.getMonth() || (now.getMonth() === birth.getMonth() && now.getDate() < birth.getDate()) ? 1 : 0));
}

function initialExam(detail: DoctorAppointmentDetail): DiagnosisInput {
  const input = newDiagnosisInput();
  input.patient.age = patientAge(detail.patient.dob);
  input.patient.sex = detail.patient.gender === "female" ? "Nữ" : "Nam";
  input.history.chiefComplaint = detail.reason;
  // Hồ sơ là nguồn cố định; chỉ nhập thêm diễn biến và khám mới trong form.
  input.history.diseases = detail.longTermFacts.filter((fact) => fact.factType === "history").map((fact) => fact.templateLabel);
  if (!input.history.diseases.length && detail.patient.medicalHistory) input.history.diseases = [detail.patient.medicalHistory];
  input.history.allergies = detail.longTermFacts.filter((fact) => fact.factType === "allergy").map((fact) => fact.templateLabel);
  if (!input.history.allergies.length && detail.patient.allergies) input.history.allergies = [detail.patient.allergies];
  input.history.drugs = detail.longTermFacts.filter((fact) => fact.factType === "medication").map((fact) => ({ id: fact.id, name: fact.templateLabel, duration: fact.detail }));
  return input;
}

function FixedInfo({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="min-w-0 space-y-1"><dt className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</dt><dd className="whitespace-pre-line text-sm leading-relaxed text-foreground">{children || "Chưa ghi nhận"}</dd></div>;
}

function Intake({ detail }: { detail: DoctorAppointmentDetail }) {
  const medication = detail.longTermFacts.filter((fact) => fact.factType === "medication").map((fact) => [fact.templateLabel, fact.detail].filter(Boolean).join(" · ")).join("\n");
  return <section aria-labelledby="intake-heading" className="overflow-hidden rounded-xl border border-border bg-card">
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-3">
      <h2 id="intake-heading" className="text-sm font-semibold">Thông tin tiếp nhận</h2>
      <span className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground"><LockKeyhole className="size-3" /> Từ hồ sơ & lịch hẹn · chỉ xem</span>
    </div>
    <dl className="grid gap-x-8 gap-y-5 p-5 md:grid-cols-2 xl:grid-cols-4">
      <div className="md:col-span-2"><FixedInfo label="Lý do đến khám">{detail.reason}</FixedInfo></div>
      <FixedInfo label="Dị ứng">{detail.patient.allergies ? <span className="font-medium text-destructive">{detail.patient.allergies}</span> : "Chưa ghi nhận"}</FixedInfo>
      <FixedInfo label="Tiền sử">{detail.patient.medicalHistory}</FixedInfo>
      {medication && <div className="md:col-span-2"><FixedInfo label="Thuốc đang dùng">{medication}</FixedInfo></div>}
      <FixedInfo label="Bác sĩ phụ trách">{detail.doctorName}</FixedInfo>
      <FixedInfo label="Thời điểm tiếp nhận">{detail.checkedInAt ? formatDateTime(detail.checkedInAt) : "Chưa check-in"}</FixedInfo>
    </dl>
  </section>;
}

function VisitActions({ detail }: { detail: DoctorAppointmentDetail }) {
  const action = useAppointmentAction(detail.id);
  const [cancelling, setCancelling] = useState(false);
  return <div className="flex flex-wrap items-center gap-2">
    {detail.status === "checked_in" && <Button variant="brand" disabled={action.isPending} onClick={() => action.mutate({ kind: "start" })}>{action.isPending ? <Loader2 className="animate-spin" /> : <ArrowRight />} Bắt đầu khám</Button>}
    {detail.status === "in_progress" && <Button variant="outline" size="sm" disabled={action.isPending} onClick={() => action.mutate({ kind: "revert-start" })}><Undo2 /> Huỷ tiếp nhận</Button>}
    {detail.status === "confirmed" && <><span className="text-xs text-muted-foreground">Chờ check-in tại quầy</span><Button variant="outline" size="sm" onClick={() => setCancelling(true)}>Huỷ lịch</Button></>}
    {cancelling && <ReasonDialog title="Huỷ lịch" options={DOCTOR_CANCEL_REASONS} onClose={() => setCancelling(false)} onSubmit={(reason) => action.mutate({ kind: "cancel", reason })} />}
  </div>;
}

export function AppointmentDetailPage({ appointmentId }: { appointmentId: string }) {
  const query = useDoctorAppointment(appointmentId);
  if (query.isPending) return <div className="mx-auto max-w-7xl space-y-5"><Skeleton className="h-24" /><Skeleton className="h-48" /><Skeleton className="h-96" /></div>;
  if (!query.data || query.isError) return <div role="alert" className="mx-auto max-w-xl space-y-3 py-20 text-center"><TriangleAlert className="mx-auto size-7 text-destructive" /><p>Không tải được thông tin buổi khám.</p><Button variant="outline" onClick={() => { void query.refetch(); }}>Thử lại</Button></div>;
  return <ExamWorkspace key={`${query.data.id}:${query.data.encounterId ?? "waiting"}`} detail={query.data} />;
}

function ExamWorkspace({ detail }: { detail: DoctorAppointmentDetail }) {
  const [input, setInput] = useState(() => initialExam(detail));
  const [photos, setPhotos] = useState<DiagnosisPhoto[]>([]);
  const [photoError, setPhotoError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [generated, setGenerated] = useState<ExamReportDraft | null>(null);
  const [reportStale, setReportStale] = useState(false);
  const vocabulary = useVocabulary();
  const reportQuery = useProfileFinalReports(detail.patient.id);
  const prediction = useMutation({ mutationFn: predictDiagnosis });
  const generation = useMutation({
    mutationFn: ({ form, diseaseId }: { form: DiagnosisInput; diseaseId: string }) => generateDiagnosisReport(form, diseaseId),
    onSuccess: (result, variables) => {
      setGenerated(toExamReport(variables.form, result, summarizeDiagnosisInput(variables.form, vocabulary.label), vocabulary.label, detail.patient.fullName));
      setReportStale(false);
    },
  });
  const busy = prediction.isPending || generation.isPending;
  const active = detail.status === "in_progress" && !!detail.encounterId;
  const summary = summarizeDiagnosisInput(input, vocabulary.label);
  const sourceSections = {
    ...deriveExamSections(input, summary, vocabulary.label, detail.patient.fullName),
    administration: [detail.patient.fullName, detail.patient.dob && `Ngày sinh: ${formatDate(detail.patient.dob)}`,
      input.patient.sex, detail.patient.phone, input.patient.occupation, input.patient.region].filter(Boolean).join(" · "),
  };
  const currentReport = reportQuery.data?.find((report) => report.encounterId === detail.encounterId);
  const pastReports = reportQuery.data?.filter((report) => report.encounterId !== detail.encounterId) ?? [];
  const hasFindings = !!(summary.lesions.length || summary.symptoms.length || summary.tests.length || input.history.courseDescription.trim());

  const invalidate = () => {
    prediction.reset(); generation.reset(); setSelected(null);
    if (generated) setReportStale(true);
  };
  const changeInput = (next: DiagnosisInput) => {
    if (busy) return;
    invalidate();
    // Không cho thay đổi dữ liệu tiếp nhận qua form khám, kể cả khi có callback cập nhật nhiều field.
    setInput({ ...next, patient: { ...next.patient, age: input.patient.age, sex: input.patient.sex }, history: {
      ...next.history, chiefComplaint: detail.reason, diseases: input.history.diseases, drugs: input.history.drugs, allergies: input.history.allergies,
    } });
  };
  const addPhotos = (files: FileList | null) => {
    if (!files) return;
    const added = Array.from(files);
    if (photos.length + added.length > 3 || added.some((file) => !["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 10 * 1024 * 1024)) {
      setPhotoError("Chọn tối đa 3 ảnh JPEG, PNG hoặc WebP; mỗi ảnh không quá 10 MB."); return;
    }
    setPhotoError(""); invalidate(); setPhotos((previous) => [...previous, ...added.map((file) => ({ id: crypto.randomUUID(), file }))]);
  };

  return <div className="mx-auto w-full max-w-[1500px] space-y-5 pb-10">
    <header className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-5">
      <div className="flex items-start gap-3">
        <Link href={doctorPaths.queue} aria-label="Quay lại danh sách khám" className="mt-1 rounded-lg border border-border p-2 text-muted-foreground hover:bg-muted"><ArrowLeft className="size-4" /></Link>
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-3"><h1 className="font-serif text-3xl font-bold tracking-tight">{detail.patient.fullName}</h1><StatusBadge status={detail.status} /></div>
          <p className="text-sm text-muted-foreground">{detail.patient.gender === "female" ? "Nữ" : "Nam"}{input.patient.age && ` · ${input.patient.age} tuổi`}{detail.patient.dob && ` · ${formatDate(detail.patient.dob)}`}{detail.patient.phone && ` · ${detail.patient.phone}`}</p>
          <p className="font-mono text-[11px] text-muted-foreground">{shortCode(detail.id)} · {formatShift(detail.scheduledAt)}{detail.checkedInAt && ` · Check-in ${formatClock(detail.checkedInAt)}`}</p>
        </div>
      </div>
      <VisitActions detail={detail} />
    </header>

    <Intake detail={detail} />

    {active ? <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.05fr)_minmax(22rem,.95fr)]">
      <section className="min-w-0 overflow-hidden rounded-xl border border-border bg-card" aria-labelledby="clinical-input-heading">
        <div className="flex items-center gap-3 border-b border-border bg-muted/30 px-5 py-4"><span className="flex size-8 items-center justify-center rounded-lg bg-brand/10 text-brand"><Plus className="size-4" /></span><div><h2 id="clinical-input-heading" className="font-serif text-xl font-semibold">Ghi nhận thăm khám</h2><p className="mt-1 text-xs text-muted-foreground">Nhập bổ sung những gì bác sĩ hỏi và khám được trong buổi này.</p></div></div>
        <ClinicalExamFields input={input} onChange={changeInput} disabled={busy} />
        <fieldset disabled={busy} className="space-y-3 border-t border-border px-5 py-4">
          <label className="block space-y-2"><span className="flex items-center gap-2 text-sm font-semibold"><ImagePlus className="size-4 text-brand" /> Ảnh tổn thương <span className="font-normal text-muted-foreground">(tối đa 3)</span></span><Input aria-label="Ảnh tổn thương" type="file" accept="image/jpeg,image/png,image/webp" multiple onChange={(event) => { addPhotos(event.target.files); event.target.value = ""; }} /></label>
          {photoError && <p role="alert" className="text-xs text-destructive">{photoError}</p>}
          {photos.map((photo) => <div key={photo.id} className="flex items-center justify-between gap-2 rounded-lg bg-muted px-3 py-2 text-xs"><span className="truncate">{photo.file.name}</span><Button type="button" variant="ghost" size="icon-xs" aria-label={`Bỏ ảnh ${photo.file.name}`} onClick={() => { invalidate(); setPhotos(photos.filter((item) => item.id !== photo.id)); }}><X /></Button></div>)}
        </fieldset>
        <div className="space-y-4 border-t border-border bg-muted/20 px-5 py-5">
          <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-sm font-semibold">Đối chiếu với tài liệu</h2><p className="mt-1 text-xs text-muted-foreground">Gợi ý hỗ trợ từ dữ kiện khám và ảnh đã chọn.</p></div><Button type="button" variant="brand" disabled={busy || (!hasFindings && !photos.length)} onClick={() => { invalidate(); prediction.mutate({ input, photos, includeClinical: hasFindings || !!detail.reason.trim() }); }}>{prediction.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />} Dự đoán bệnh</Button></div>
          {prediction.isError && <p role="alert" className="text-sm text-destructive">Chưa dự đoán được. Dữ kiện đã nhập vẫn được giữ; vui lòng thử lại.</p>}
          {prediction.data?.warning && <p role="status" className="text-xs text-warning">{prediction.data.warning}</p>}
          {prediction.data?.imagePredictions?.map((image, index) => <div key={index} className="rounded-lg border border-border bg-background p-3"><h3 className="text-sm font-semibold">CNN · {image.name}</h3>{image.warning && <p className="text-xs text-warning">{image.warning}</p>}<ul className="mt-2 space-y-1">{image.top.map((row) => <li key={row.disease} className="flex justify-between text-xs"><span>{row.disease}</span><span>{(row.confidence * 100).toFixed(1)}%</span></li>)}</ul></div>)}
          {prediction.data?.steps.includes("graph_match") && <div className="space-y-3">
            <h3 className="text-sm font-semibold">Bệnh phù hợp · chọn một bệnh để tạo báo cáo</h3>
            {!prediction.data.candidates.length && <p className="text-sm text-muted-foreground">Chưa đủ dữ kiện để gợi ý bệnh. Bổ sung kết quả khám rồi dự đoán lại.</p>}
            {prediction.data.candidates.map((candidate, index) => <div key={candidate.disease_id ?? candidate.name} className={cn("space-y-3 rounded-lg border bg-background p-4", selected === candidate.disease_id ? "border-brand ring-1 ring-brand" : "border-border")}>
              <div className="flex items-start justify-between gap-3"><div><p className="text-sm font-semibold">{index + 1}. {candidate.name}</p><p className="mt-1 font-mono text-[11px] text-muted-foreground">Điểm {candidate.score.toFixed(1)} · mức phù hợp {candidate.confidence}</p></div><Button variant={selected === candidate.disease_id ? "brand" : "outline"} size="sm" aria-pressed={selected === candidate.disease_id} disabled={busy || !candidate.disease_id} onClick={() => { setSelected(candidate.disease_id ?? null); generation.reset(); if (generated) setReportStale(true); }}>{selected === candidate.disease_id ? <><Check /> Đã chọn</> : "Chọn bệnh"}</Button></div>
              {candidate.explanation && <p className="text-xs leading-relaxed"><CitedText text={candidate.explanation} sources={prediction.data?.sources ?? []} /></p>}
              {candidate.evidence && <blockquote className="border-l-2 border-brand/40 pl-3 text-xs leading-relaxed text-muted-foreground">{candidate.evidence.quote}<cite className="mt-1 block not-italic">{candidate.evidence.title} · trang {candidate.evidence.original_page}</cite></blockquote>}
              {candidate.matched.length > 0 && <p className="text-xs"><span className="font-medium text-success">Khớp: </span>{candidate.matched.join(", ")}</p>}
              {candidate.contradicted.length > 0 && <p className="text-xs"><span className="font-medium text-destructive">Lệch: </span>{candidate.contradicted.join(", ")}</p>}
              {(candidate.missing.length > 0 || !!candidate.additionalInformation?.length) && <p className="text-xs"><span className="font-medium text-warning">Cần bổ sung: </span>{[...candidate.missing, ...(candidate.additionalInformation ?? [])].join("; ")}</p>}
            </div>)}
            {prediction.data.candidates.length > 0 && <Button variant="brand" className="w-full" disabled={!selected || busy} onClick={() => selected && generation.mutate({ form: input, diseaseId: selected })}>{generation.isPending ? <Loader2 className="animate-spin" /> : <ClipboardList />} Tạo & điền báo cáo kết luận</Button>}
          </div>}
          {generation.isError && <p role="alert" className="text-xs text-destructive">Chưa tạo được báo cáo. Hãy thử lại; dữ kiện vẫn được giữ.</p>}
          {generation.isSuccess && <p role="status" className="text-xs text-success">Đã điền nội dung vào phiếu kết luận bên cạnh. Bác sĩ kiểm tra trước khi lưu.</p>}
          <p className="text-[11px] leading-relaxed text-muted-foreground">{DISCLAIMER}</p>
        </div>
      </section>
      <section className="min-w-0 overflow-hidden rounded-xl border border-border bg-card xl:sticky xl:top-4 xl:max-h-[calc(100dvh-2rem)] xl:overflow-y-auto" aria-labelledby="conclusion-heading">
        <div className="border-b border-border bg-muted/30 px-6 py-4"><p className="font-mono text-[10px] uppercase tracking-widest text-brand">Phiếu kết luận</p><h2 id="conclusion-heading" className="mt-1 font-serif text-xl font-semibold">Báo cáo khám & điều trị</h2><p className="mt-2 text-xs text-muted-foreground">Thông tin tiếp nhận và kết quả khám tự điền. Bác sĩ hoàn thiện chẩn đoán, biện luận và hướng xử trí.</p></div>
        <EncounterFinalizeInline encounterId={detail.encounterId!} generated={generated} reportStale={reportStale} sourceSections={sourceSections} onDone={() => undefined} />
      </section>
    </div> : detail.status === "done" ? <section className="overflow-hidden rounded-xl border border-border bg-card">
      {reportQuery.isPending ? <Skeleton className="m-5 h-64" /> : reportQuery.isError ? <div role="alert" className="space-y-3 p-6"><h2 className="font-serif text-xl font-semibold">Báo cáo đã chốt</h2><p className="text-sm text-destructive">Không tải được báo cáo kết luận. Chưa thể hiển thị nội dung của lần khám này.</p><Button variant="outline" onClick={() => { void reportQuery.refetch(); }}>Thử lại</Button></div> : currentReport ? <FinalReportDetail report={{ ...currentReport, patient: detail.patient } satisfies FinalReportItem} /> : <p className="p-6 text-sm text-muted-foreground">Không tìm thấy báo cáo gắn với lần khám này.</p>}
    </section> : <section className="rounded-xl border border-dashed border-border bg-card p-8 text-center"><h2 className="font-serif text-xl font-semibold">{detail.status === "checked_in" ? "Sẵn sàng tiếp nhận khám" : "Buổi khám chưa được mở"}</h2><p className="mt-2 text-sm text-muted-foreground">{detail.status === "checked_in" ? "Bấm Bắt đầu khám để ghi nhận kết quả và lập báo cáo." : detail.status === "confirmed" ? "Bệnh nhân cần check-in tại quầy trước khi bác sĩ tiếp nhận." : "Lịch đã huỷ hoặc không đến; thông tin tiếp nhận được giữ để đối chiếu."}</p></section>}

    <details className="rounded-xl border border-border bg-card px-5 py-4"><summary className="cursor-pointer text-sm font-semibold">Lịch sử khám trước đây</summary><div className="mt-4 space-y-3">{reportQuery.isPending ? <Skeleton className="h-20" /> : reportQuery.isError ? <p role="alert" className="text-sm text-muted-foreground">Không tải được lịch sử khám.</p> : !pastReports.length ? <p className="text-sm text-muted-foreground">Chưa có báo cáo khám trước đây.</p> : pastReports.map((report) => <div key={report.id} className="border-t border-border pt-3"><p className="text-xs text-muted-foreground">{formatDateTime(report.createdAt)} · {report.doctorName}</p><p className="mt-1 text-sm font-medium">{report.diagnosis}</p></div>)}</div></details>
  </div>;
}
