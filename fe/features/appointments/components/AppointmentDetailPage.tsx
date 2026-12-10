"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { IMAGE_MODEL_OPTIONS } from "@/features/chat/constants";
import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Save, ImagePlus, LockKeyhole, Loader2, PanelLeftClose, PanelLeftOpen, Plus, TriangleAlert, Undo2, X } from "lucide-react";
import { Topbar } from "@/components/layout/sidebar-shell";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { FinalReportDetail, type FinalReportItem } from "@/features/doctor";
import { useProfileFinalReports } from "@/features/doctor/hooks";
import { doctorPaths } from "@/features/doctor/routes";
import { ReportComposer, CnnModelSelect, DISCLAIMER, MethodRankings, deriveExamSections, generateDiagnosisReport, newDiagnosisInput, predictDiagnosis, summarizeDiagnosisInput, toExamReport, useVocabulary, type DiagnosisInput, type DiagnosisPhoto, type ExamReportDraft } from "@/features/diagnosis";
import { formatDate } from "@/lib/utils";
import { DOCTOR_CANCEL_REASONS, formatDateTime, formatShift } from "../constants";
import { useAppointmentAction, useDoctorAppointment, useClinicalNotes, useSaveClinicalNotes } from "../hooks";
import { appointmentApi, errorMessage } from "../api";
import type { DoctorAppointmentDetail, ClinicalNotesDraft, StoredImage } from "../types";
import { ClinicalExamFields } from "./ClinicalExamFields";
import { type ConclusionDraftHandle, EncounterFinalizeInline } from "./EncounterFinalizeDialog";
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

// nháp lưu cả phần tiếp nhận; hồ sơ và lịch hẹn hiện tại vẫn là nguồn đúng cho phần đó
function notesFromDraft(detail: DoctorAppointmentDetail, draft: DiagnosisInput | null): DiagnosisInput {
  const base = initialExam(detail);
  if (!draft) return base;
  return {
    ...base, ...draft,
    patient: { ...base.patient, ...draft.patient, age: base.patient.age, sex: base.patient.sex },
    history: { ...base.history, ...draft.history, chiefComplaint: base.history.chiefComplaint, diseases: base.history.diseases, drugs: base.history.drugs, allergies: base.history.allergies },
  };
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
      <div className="md:col-span-2 xl:col-span-4"><FixedInfo label="Họ tên"><span className="font-serif text-xl font-bold">{detail.patient.fullName}</span></FixedInfo></div>
      <FixedInfo label="Ngày sinh">{detail.patient.dob && formatDate(detail.patient.dob)}</FixedInfo>
      <FixedInfo label="Giới tính / tuổi">{detail.patient.gender === "female" ? "Nữ" : "Nam"}{patientAge(detail.patient.dob) && ` · ${patientAge(detail.patient.dob)} tuổi`}</FixedInfo>
      <FixedInfo label="Số điện thoại">{detail.patient.phone}</FixedInfo>
      <FixedInfo label="Lịch khám">{formatShift(detail.scheduledAt)}</FixedInfo>
      <div className="md:col-span-2"><FixedInfo label="Lý do đến khám">{detail.reason}</FixedInfo></div>
      <FixedInfo label="Dị ứng">{detail.patient.allergies ? <span className="font-medium text-destructive">{detail.patient.allergies}</span> : "Chưa ghi nhận"}</FixedInfo>
      <FixedInfo label="Tiền sử">{detail.patient.medicalHistory}</FixedInfo>
      {medication && <div className="md:col-span-2"><FixedInfo label="Thuốc đang dùng">{medication}</FixedInfo></div>}
      <FixedInfo label="Bác sĩ phụ trách">{detail.doctorName}</FixedInfo>
      <FixedInfo label="Thời điểm tiếp nhận">{detail.checkedInAt ? formatDateTime(detail.checkedInAt) : "Chưa check-in"}</FixedInfo>
      {detail.images.length > 0 && <div className="md:col-span-2 xl:col-span-2"><FixedInfo label="Ảnh bệnh nhân gửi khi đặt lịch"><div className="max-w-md pt-1"><ImageGrid images={detail.images} /></div></FixedInfo></div>}
    </dl>
  </section>;
}

function VisitActions({ detail }: { detail: DoctorAppointmentDetail }) {
  const action = useAppointmentAction(detail.id);
  const [cancelling, setCancelling] = useState(false);
  return <div className="flex flex-wrap items-center gap-2">
    {detail.status === "checked_in" && <Button variant="brand" disabled={action.isPending} onClick={() => action.mutate({ kind: "start" })}>{action.isPending ? <Loader2 className="animate-spin" /> : <ArrowRight />} Bắt đầu khám</Button>}
    {detail.status === "in_progress" && <Button variant="outline" size="sm" aria-label="Huỷ tiếp nhận" disabled={action.isPending} onClick={() => action.mutate({ kind: "revert-start" })}><Undo2 /><span className="hidden sm:inline">Huỷ tiếp nhận</span><span className="sm:hidden">Huỷ</span></Button>}
    {detail.status === "confirmed" && <><span className="text-xs text-muted-foreground">Chờ check-in tại quầy</span><Button variant="outline" size="sm" onClick={() => setCancelling(true)}>Huỷ lịch</Button></>}
    {cancelling && <ReasonDialog title="Huỷ lịch" options={DOCTOR_CANCEL_REASONS} onClose={() => setCancelling(false)} onSubmit={(reason) => action.mutate({ kind: "cancel", reason })} />}
  </div>;
}

/** Ảnh tải lại trang thì không còn File gốc: lấy lại từ link tạm của MinIO để gửi CNN. */
async function photosOf(images: StoredImage[], files: Map<string, File>): Promise<DiagnosisPhoto[]> {
  return Promise.all(images.map(async (image) => {
    const kept = files.get(image.id);
    if (kept) return { id: image.id, file: kept };
    const response = await fetch(image.url);
    if (!response.ok) throw new Error(`Không tải lại được ảnh ${image.fileName}`);
    const blob = await response.blob();
    return { id: image.id, file: new File([blob], image.fileName || `${image.id}.jpg`, { type: blob.type }) };
  }));
}

function ImageGrid({ images, onRemove }: { images: StoredImage[]; onRemove?: (image: StoredImage) => void }) {
  return <div className="grid grid-cols-3 gap-2">
    {images.map((image) => <figure key={image.id} className="relative min-w-0">
      <a href={image.url} target="_blank" rel="noreferrer">
        {/* link tạm của MinIO, không đi qua Next Image */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={image.url} alt={image.fileName} className="aspect-square w-full rounded-md border border-border object-cover" />
      </a>
      {onRemove && <Button type="button" variant="secondary" size="icon-xs" className="absolute right-1 top-1" aria-label={`Xoá ảnh ${image.fileName}`} onClick={() => onRemove(image)}><X /></Button>}
    </figure>)}
  </div>;
}

// nháp chỉ có khi lần khám đang mở; đợi tải xong mới dựng form để giá trị khởi tạo lấy từ nháp
function ExamWorkspaceLoader({ detail }: { detail: DoctorAppointmentDetail }) {
  const active = detail.status === "in_progress" && !!detail.encounterId;
  const draft = useClinicalNotes(active ? detail.encounterId : null);
  if (active && draft.isPending) return <div className="mx-auto max-w-7xl space-y-5"><Skeleton className="h-24" /><Skeleton className="h-96" /></div>;
  if (active && draft.isError) return <div role="alert" className="mx-auto max-w-xl space-y-3 py-20 text-center"><TriangleAlert className="mx-auto size-7 text-destructive" /><p>Không tải được nháp thăm khám.</p><Button variant="outline" onClick={() => { void draft.refetch(); }}>Thử lại</Button></div>;
  return <ExamWorkspace key={`${detail.id}:${detail.encounterId ?? "waiting"}`} detail={detail} draft={draft.data ?? null} />;
}

export function AppointmentDetailPage({ appointmentId }: { appointmentId: string }) {
  const query = useDoctorAppointment(appointmentId);
  if (query.isPending) return <div className="mx-auto max-w-7xl space-y-5"><Skeleton className="h-24" /><Skeleton className="h-48" /><Skeleton className="h-96" /></div>;
  if (!query.data || query.isError) return <div role="alert" className="mx-auto max-w-xl space-y-3 py-20 text-center"><TriangleAlert className="mx-auto size-7 text-destructive" /><p>Không tải được thông tin buổi khám.</p><Button variant="outline" onClick={() => { void query.refetch(); }}>Thử lại</Button></div>;
  return <ExamWorkspaceLoader detail={query.data} />;
}

function ExamWorkspace({ detail, draft }: { detail: DoctorAppointmentDetail; draft: ClinicalNotesDraft | null }) {
  const [input, setInput] = useState(() => notesFromDraft(detail, draft?.clinicalNotes ?? null));
  const [draftSavedAt, setDraftSavedAt] = useState(draft?.updatedAt ?? null);
  const [draftDirty, setDraftDirty] = useState(false);
  const draftRevision = useRef(0);
  const markDraftDirty = () => { draftRevision.current += 1; setDraftDirty(true); };
  const saveDraft = useSaveClinicalNotes(detail.encounterId ?? "");
  const conclusionRef = useRef<ConclusionDraftHandle>(null);
  const [savedPrediction, setSavedPrediction] = useState(draft?.reportOutput?.prediction ?? null);
  const [images, setImages] = useState<StoredImage[]>(draft?.images ?? []);
  // file gốc của ảnh vừa chọn trong phiên này, để gửi CNN mà không phải tải lại từ MinIO
  const files = useRef(new Map<string, File>());
  const [uploading, setUploading] = useState(false);
  const [imageModel, setImageModel] = useState(IMAGE_MODEL_OPTIONS[0].id);
  const [photoError, setPhotoError] = useState("");
  // thu gọn khung khám để phiếu kết luận rộng hết trang khi đọc/sửa báo cáo
  const [examCollapsed, setExamCollapsed] = useState(false);
  const [selected, setSelected] = useState<string | null>(draft?.reportOutput?.selectedDisease ?? null);
  const [generated, setGenerated] = useState<ExamReportDraft | null>(draft?.reportOutput?.generated ?? null);
  const [reportInstructions, setReportInstructions] = useState(draft?.reportOutput?.instructions ?? "");
  const [reportStale, setReportStale] = useState(draft?.reportOutput?.stale ?? false);
  const vocabulary = useVocabulary();
  const reportQuery = useProfileFinalReports(detail.patient.id);
  const prediction = useMutation({
    mutationFn: async (args: { input: DiagnosisInput; includeClinical: boolean; imageModel: string }) => predictDiagnosis({ ...args, photos: await photosOf(images, files.current) }),
    onSuccess: () => markDraftDirty(),
  });
  const generation = useMutation({
    mutationFn: ({ form, diseaseId, instructions }: { form: DiagnosisInput; diseaseId: string; instructions: string }) => generateDiagnosisReport(form, diseaseId, instructions),
    onSuccess: (result, variables) => {
      setGenerated(toExamReport(variables.form, result, summarizeDiagnosisInput(variables.form, vocabulary.label), vocabulary.label, detail.patient.fullName));
      setReportStale(false);
      markDraftDirty();
    },
  });
  const predictionData = prediction.data ?? savedPrediction;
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
    prediction.reset(); setSavedPrediction(null); generation.reset(); setSelected(null);
    if (generated) setReportStale(true);
  };
  const changeInput = (next: DiagnosisInput) => {
    if (busy) return;
    invalidate();
    markDraftDirty();
    // Không cho thay đổi dữ liệu tiếp nhận qua form khám, kể cả khi có callback cập nhật nhiều field.
    setInput({ ...next, patient: { ...next.patient, age: input.patient.age, sex: input.patient.sex }, history: {
      ...next.history, chiefComplaint: detail.reason, diseases: input.history.diseases, drugs: input.history.drugs, allergies: input.history.allergies,
    } });
  };
  // ảnh lưu ngay vào lần khám (không đợi Lưu nháp) để tải lại trang và phiếu kết luận vẫn có ảnh
  const addPhotos = async (selected: FileList | null) => {
    if (!selected || !detail.encounterId) return;
    const added = Array.from(selected);
    if (images.length + added.length > 3 || added.some((file) => !["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 10 * 1024 * 1024)) {
      setPhotoError("Chọn tối đa 3 ảnh JPEG, PNG hoặc WebP; mỗi ảnh không quá 10 MB."); return;
    }
    setPhotoError(""); invalidate(); setUploading(true);
    try {
      for (const file of added) {
        const saved = await appointmentApi.addExamImage(detail.encounterId, file);
        files.current.set(saved.id, file);
        setImages((previous) => [...previous, saved]);
      }
    } catch (error) {
      setPhotoError(`Không lưu được ảnh: ${errorMessage(error)}`);
    } finally {
      setUploading(false);
    }
  };
  const removePhoto = async (image: StoredImage) => {
    if (!detail.encounterId) return;
    try {
      await appointmentApi.removeExamImage(detail.encounterId, image.id);
      invalidate(); files.current.delete(image.id); setImages((previous) => previous.filter((item) => item.id !== image.id));
    } catch (error) {
      setPhotoError(`Không xoá được ảnh: ${errorMessage(error)}`);
    }
  };

  const handleSaveDraft = () => {
    const savingRevision = draftRevision.current;
    saveDraft.mutate({ input, output: {
      conclusion: conclusionRef.current?.getDraft() ?? draft?.reportOutput?.conclusion ?? null,
      generated, instructions: reportInstructions, stale: reportStale, selectedDisease: selected, prediction: predictionData,
    } }, { onSuccess: (saved) => {
      setDraftSavedAt(saved.updatedAt);
      if (savingRevision === draftRevision.current) setDraftDirty(false);
    } });
  };

  return <div className="mx-auto w-full max-w-[1500px] space-y-5 pb-10">
    <Topbar>
      <Link href={doctorPaths.queue} aria-label="Quay lại danh sách khám" className="shrink-0 rounded-lg p-2 text-muted-foreground hover:bg-muted"><ArrowLeft className="size-4" /></Link>
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 items-center gap-2">
          <h1 className="truncate font-serif text-lg font-semibold text-foreground">{detail.patient.fullName}</h1>
          <StatusBadge status={detail.status} />
        </div>
        <p className="truncate text-xs text-muted-foreground">
          {[formatShift(detail.scheduledAt), detail.doctorName, detail.reason].filter(Boolean).join(" · ")}
        </p>
      </div>
      {active && <div className="flex shrink-0 items-center gap-2">
        <span role="status" className="hidden max-w-40 text-right text-[11px] text-muted-foreground md:block">{saveDraft.isPending ? "Đang lưu…" : draftDirty ? "Có thay đổi chưa lưu" : draftSavedAt ? `Đã lưu ${formatDateTime(draftSavedAt)}` : "Chưa lưu nháp"}</span>
        <Button type="button" variant="brand" size="sm" disabled={busy || saveDraft.isPending || !detail.encounterId}
          title="Lưu cả dữ kiện khám và phiếu kết luận đang điền" onClick={handleSaveDraft}>
          {saveDraft.isPending ? <Loader2 className="animate-spin" /> : <Save />} Lưu nháp
        </Button>
      </div>}
      <div className="shrink-0"><VisitActions detail={detail} /></div>
    </Topbar>

    {/* đã chốt thì mục 1 của báo cáo đã có thông tin hành chính, không lặp khối tiếp nhận */}
    {!(detail.status === "done" && currentReport) && <Intake detail={detail} />}

    {active ? <div className={examCollapsed ? "grid items-start gap-5" : "grid items-start gap-5 xl:grid-cols-[minmax(0,1.05fr)_minmax(22rem,.95fr)]"}>
      <section hidden={examCollapsed} className="min-w-0 overflow-hidden rounded-xl border border-border bg-card" aria-labelledby="clinical-input-heading">
        <div className="flex items-center gap-3 border-b border-border bg-muted/30 px-5 py-4"><span className="flex size-8 items-center justify-center rounded-lg bg-brand/10 text-brand"><Plus className="size-4" /></span><div><h2 id="clinical-input-heading" className="font-serif text-xl font-semibold">Ghi nhận thăm khám</h2><p className="mt-1 text-xs text-muted-foreground">Nhập bổ sung những gì bác sĩ hỏi và khám được trong buổi này.</p></div>
        </div>
        <ClinicalExamFields input={input} onChange={changeInput} disabled={busy} />
        <fieldset disabled={busy || uploading} className="space-y-3 border-t border-border px-5 py-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-2 text-sm font-semibold"><ImagePlus className="size-4 text-brand" /> Ảnh tổn thương <span className="font-normal text-muted-foreground">{images.length}/3 · lưu ngay vào lần khám</span></span>
            <label className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted ${images.length >= 3 ? "pointer-events-none opacity-50" : ""}`}>
              {uploading ? <Loader2 className="size-3.5 animate-spin" /> : <ImagePlus className="size-3.5" />}{uploading ? "Đang lưu…" : "Chọn ảnh"}
              <input className="sr-only" aria-label="Ảnh tổn thương" type="file" accept="image/jpeg,image/png,image/webp" multiple disabled={images.length >= 3} onChange={(event) => { void addPhotos(event.target.files); event.target.value = ""; }} />
            </label>
          </div>
          {photoError && <p role="alert" className="text-xs text-destructive">{photoError}</p>}
          {images.length > 0 && <ImageGrid images={images} onRemove={(image) => { void removePhoto(image); }} />}
          <CnnModelSelect value={imageModel} onChange={(value) => { invalidate(); setImageModel(value); }} />
        </fieldset>
        <div className="space-y-4 border-t border-border bg-muted/20 px-5 py-5">
          {prediction.isError && <p role="alert" className="text-sm text-destructive">Chưa dự đoán được. Dữ kiện đã nhập vẫn được giữ; vui lòng thử lại.</p>}
          {predictionData?.imagePredictions?.map((image, index) => <div key={index} className="rounded-lg border border-border bg-background p-3"><h3 className="text-sm font-semibold">Điểm ảnh · {image.name}</h3>{image.warning && <p className="text-xs text-warning">{image.warning}</p>}<ul className="mt-2 space-y-1">{image.top.map((row) => <li key={row.disease} className="flex justify-between text-xs"><span>{row.name ? `${row.name} (${row.disease})` : row.disease}</span><span>{(row.confidence * 100).toFixed(1)}%</span></li>)}</ul></div>)}
          <ReportComposer candidates={predictionData?.candidates ?? []} sources={predictionData?.sources ?? []}
            predictionComplete={!!predictionData} predicting={prediction.isPending} predictionWarning={predictionData?.warning}
            canPredict={(hasFindings || !!images.length) && !uploading} onPredict={() => { invalidate(); prediction.mutate({ input, includeClinical: hasFindings || !!detail.reason.trim(), imageModel }); }}
            selected={selected} onSelect={(id) => { setSelected(id); markDraftDirty(); generation.reset(); if (generated) setReportStale(true); }}
            instructions={reportInstructions} onInstructionsChange={(value) => { setReportInstructions(value); markDraftDirty(); generation.reset(); if (generated) setReportStale(true); }}
            busy={busy} generating={generation.isPending} hasImages={!!predictionData?.imagePredictions?.length}
            onGenerate={() => selected && generation.mutate({ form: input, diseaseId: selected, instructions: reportInstructions })}>
            {generation.isError && <p role="alert" className="text-xs text-destructive">Chưa tạo được báo cáo. Hãy thử lại; dữ kiện vẫn được giữ.</p>}
            {generation.isSuccess && <p role="status" className="text-xs text-success">Đã điền vào phiếu kết luận. Bác sĩ kiểm tra trước khi lưu.</p>}
          </ReportComposer>
          {predictionData && <details className="rounded-lg border border-border bg-card p-3"><summary className="cursor-pointer text-xs font-medium">Xem xếp hạng graph và ảnh</summary><div className="mt-3"><MethodRankings data={predictionData} /></div></details>}
          <p className="text-[11px] leading-relaxed text-muted-foreground">{DISCLAIMER}</p>
        </div>
      </section>
      <section className={examCollapsed ? "min-w-0 overflow-hidden rounded-xl border border-border bg-card" : "min-w-0 overflow-hidden rounded-xl border border-border bg-card xl:sticky xl:top-20 xl:max-h-[calc(100dvh-6rem)] xl:overflow-y-auto"} aria-labelledby="conclusion-heading">
        <div className="border-b border-border bg-muted/30 px-6 py-4"><div className="flex items-start justify-between gap-3"><p className="font-mono text-[10px] uppercase tracking-widest text-brand">Phiếu kết luận</p><Button type="button" variant="ghost" size="sm" className="-mt-1 hidden xl:inline-flex" onClick={() => setExamCollapsed(!examCollapsed)}>{examCollapsed ? <PanelLeftOpen /> : <PanelLeftClose />}{examCollapsed ? "Hiện khung khám" : "Thu gọn khung khám"}</Button></div><h2 id="conclusion-heading" className="mt-1 font-serif text-xl font-semibold">Báo cáo khám & điều trị</h2><p className="mt-2 text-xs text-muted-foreground">Thông tin tiếp nhận và kết quả khám tự điền. Bác sĩ hoàn thiện chẩn đoán, biện luận và hướng xử trí.</p></div>
        <EncounterFinalizeInline encounterId={detail.encounterId!} generated={generated} reportStale={reportStale} sourceSections={sourceSections} initialDraft={draft?.reportOutput?.conclusion} draftRef={conclusionRef} onEdited={markDraftDirty} onDone={() => undefined} />
      </section>
    </div> : detail.status === "done" ? <section className="overflow-hidden rounded-xl border border-border bg-card">
      {reportQuery.isPending ? <Skeleton className="m-5 h-64" /> : reportQuery.isError ? <div role="alert" className="space-y-3 p-6"><h2 className="font-serif text-xl font-semibold">Báo cáo đã chốt</h2><p className="text-sm text-destructive">Không tải được báo cáo kết luận. Chưa thể hiển thị nội dung của lần khám này.</p><Button variant="outline" onClick={() => { void reportQuery.refetch(); }}>Thử lại</Button></div> : currentReport ? <FinalReportDetail report={{ ...currentReport, patient: detail.patient } satisfies FinalReportItem} /> : <p className="p-6 text-sm text-muted-foreground">Không tìm thấy báo cáo gắn với lần khám này.</p>}
    </section> : <section className="rounded-xl border border-dashed border-border bg-card p-8 text-center"><h2 className="font-serif text-xl font-semibold">{detail.status === "checked_in" ? "Sẵn sàng tiếp nhận khám" : "Buổi khám chưa được mở"}</h2><p className="mt-2 text-sm text-muted-foreground">{detail.status === "checked_in" ? "Bấm Bắt đầu khám để ghi nhận kết quả và lập báo cáo." : detail.status === "confirmed" ? "Bệnh nhân cần check-in tại quầy trước khi bác sĩ tiếp nhận." : "Lịch đã huỷ hoặc không đến; thông tin tiếp nhận được giữ để đối chiếu."}</p></section>}

    <details className="rounded-xl border border-border bg-card px-5 py-4 print:hidden">
      <summary className="cursor-pointer text-sm font-semibold">Lịch sử khám trước đây</summary>
      <div className="mt-4 space-y-3">
        {reportQuery.isPending ? <Skeleton className="h-20" />
          : reportQuery.isError ? <p role="alert" className="text-sm text-muted-foreground">Không tải được lịch sử khám.</p>
          : !pastReports.length ? <p className="text-sm text-muted-foreground">Chưa có báo cáo khám trước đây.</p>
          : pastReports.map((report) => (
            <details key={report.id} className="border-t border-border pt-3">
              <summary className="cursor-pointer">
                <span className="text-xs text-muted-foreground">{formatDateTime(report.createdAt)} · {report.doctorName}</span>
                <span className="mt-1 block text-sm font-medium">{report.diagnosis}</span>
              </summary>
              <div className="mt-3"><FinalReportDetail report={{ ...report, patient: detail.patient }} printable={false} /></div>
            </details>
          ))}
      </div>
    </details>
  </div>;
}
