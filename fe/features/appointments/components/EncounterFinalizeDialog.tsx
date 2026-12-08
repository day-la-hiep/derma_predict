"use client";

import { useImperativeHandle, useState, type Ref } from "react";
import { CheckCircle2, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { EMPTY_FINALIZE, FinalReportForm, isFinalizeComplete, newReportSections, serializeReportSections } from "@/features/doctor";
import type { ExamReportDraft } from "@/features/diagnosis";
import type { FinalizeInput, ReportSections } from "@/features/doctor";
import { useDoctorAppointment, useEncounterDraft, useFinalizeEncounter } from "../hooks";
import type { ConclusionDraft, EncounterDraft } from "../types";

export interface ConclusionDraftHandle {
  getDraft: () => ConclusionDraft;
}

interface DraftProps {
  initialDraft?: ConclusionDraft | null;
  draftRef?: Ref<ConclusionDraftHandle>;
  onEdited?: () => void;
}

function Form({ encounterId, draft, onDone, generated, sourceSections, reportStale = false, initialDraft, draftRef, onEdited }: { encounterId: string; draft: EncounterDraft; onDone: () => void; generated?: ExamReportDraft | null; reportStale?: boolean; sourceSections?: Partial<ReportSections> } & DraftProps) {
  const [storedValue, setValue] = useState<FinalizeInput>({ ...EMPTY_FINALIZE, facts: sourceSections ? draft.facts.filter((fact) => ["allergy", "history", "medication"].includes(fact.factType)) : draft.facts, ...generated, ...initialDraft?.value });
  const [code, setCode] = useState(() => initialDraft?.diagnosisCode ?? (generated ? draft.diagnosisOptions.find((option) => option.label.toLocaleLowerCase("vi") === generated.diagnosis.toLocaleLowerCase("vi"))?.code ?? "OTHER" : ""));
  const finalize = useFinalizeEncounter(encounterId);
  const [appliedReport, setAppliedReport] = useState(generated);
  if (generated && generated !== appliedReport) {
    // Nhận bản nháp mới nhưng giữ dữ kiện nguồn và ảnh đã chọn trong form.
    setAppliedReport(generated);
    setValue((previous) => ({ ...previous, ...generated }));
    const selected = draft.diagnosisOptions.find((option) => option.label.toLocaleLowerCase("vi") === generated.diagnosis.toLocaleLowerCase("vi"));
    setCode(selected?.code ?? "OTHER");
  }
  // mô tả bệnh nhân nhập lúc đặt lịch, để bác sĩ đối chiếu khi viết kết luận
  const { data: appointment } = useDoctorAppointment(draft.appointmentId);
  const sections = sourceSections ? { ...(storedValue.reportSections ?? newReportSections(draft.patient, appointment?.reason)), ...sourceSections } : storedValue.reportSections;
  const value = sections ? { ...storedValue, reportSections: sections,
    ...serializeReportSections(sections, storedValue.diagnosis, storedValue.reasoning) } : storedValue;


  useImperativeHandle(draftRef, () => ({ getDraft: () => ({ value, diagnosisCode: code }) }));

  const toggleImage = (fileId: string) => {
    onEdited?.();
    setValue((p) => ({
      ...p,
      images: p.images.some((i) => i.fileId === fileId)
        ? p.images.filter((i) => i.fileId !== fileId)
        : [...p.images, { fileId, bodySite: "", description: "", confirmedLabel: null }],
    }));
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (reportStale || finalize.isPending || !isFinalizeComplete(value) || !code) return;
    finalize.mutate(
      { body: value, diagnosisCode: code },
      {
        onSuccess: () => {
          toast.success("Đã lưu kết luận");
          onDone();
        },
      }
    );
  };

  return (
    <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-6 py-5">
        <FinalReportForm value={value} onChange={(next) => { setValue(next); onEdited?.(); }} patient={draft.patient} reason={appointment?.reason} readonlySource={!!sourceSections} aiSuggestions={appliedReport ?? undefined} sourceLinks={appliedReport?.sourceLinks}
          diagnosisCode={(
        <section className="space-y-1.5">
          <div className="text-xs font-semibold">Mã chẩn đoán</div>
          <Select value={code} onValueChange={(next) => { setCode(next); onEdited?.(); }}>
            <SelectTrigger className="w-72" aria-label="Mã chẩn đoán">
              <SelectValue placeholder="Chọn mã" />
            </SelectTrigger>
            <SelectContent>
              {draft.diagnosisOptions.map((o) => (
                <SelectItem key={o.code} value={o.code}>
                  {o.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </section>
          )} />
        {draft.images.length > 0 && (
          <section className="space-y-2">
            <div className="text-xs font-semibold">Ảnh bệnh (chọn để gắn vào kết luận)</div>
            <div className="flex flex-wrap gap-3">
              {draft.images.map((img) => {
                const picked = value.images.find((i) => i.fileId === img.fileId);
                return (
                  <div key={img.fileId} className="w-40 space-y-1">
                    <button
                      type="button"
                      onClick={() => toggleImage(img.fileId)}
                      className={`overflow-hidden rounded-lg border ${picked ? "border-brand ring-2 ring-brand" : "border-border"}`}
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      {img.url && <img src={img.url} alt={img.fileName} className="size-40 object-cover" />}
                    </button>
                    <div className="text-[10px] text-muted-foreground">
                      CNN gợi ý: {img.topK[0] ? `${img.topK[0].labelName} (${Math.round(img.topK[0].score * 100)}%)` : "—"}
                    </div>
                    {picked && (
                      <Select
                        value={picked.confirmedLabel ?? ""}
                        onValueChange={(v) => {
                          onEdited?.(); setValue((p) => ({ ...p, images: p.images.map((i) => (i.fileId === img.fileId ? { ...i, confirmedLabel: v } : i)) })); }
                        }
                      >
                        <SelectTrigger size="sm" className="h-7 text-[11px]" aria-label="Nhãn xác nhận">
                          <SelectValue placeholder="Nhãn xác nhận" />
                        </SelectTrigger>
                        <SelectContent>
                          {draft.diagnosisOptions.map((o) => (
                            <SelectItem key={o.code} value={o.code}>
                              {o.label}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </div>
      {reportStale && <p role="alert" className="px-6 py-2 text-xs text-warning">Thông số hoặc bệnh đã chọn đã thay đổi. Hãy dự đoán và tạo lại báo cáo trước khi hoàn thành.</p>}
      <div className="flex justify-end border-t border-border px-6 py-3.5">
        <Button type="submit" variant="brand" disabled={reportStale || !isFinalizeComplete(value) || !code || finalize.isPending}>
          {finalize.isPending ? <Loader2 className="size-4 animate-spin" /> : <CheckCircle2 className="size-4" />}
          Hoàn thành buổi khám
        </Button>
      </div>
    </form>
  );
}

/** Form kết luận nhúng trong trang chi tiết ca khám (mô tả ban đầu đã hiện ở cột bên) */
export function EncounterFinalizeInline({ encounterId, onDone, generated, reportStale, sourceSections, initialDraft, draftRef, onEdited }: { encounterId: string; onDone: () => void; generated?: ExamReportDraft | null; reportStale?: boolean; sourceSections?: Partial<ReportSections> } & DraftProps) {
  const { data: draft, isLoading, isError } = useEncounterDraft(encounterId);
  if (isLoading) return <Skeleton className="m-6 h-40 rounded-xl" />;
  if (isError || !draft) return <p className="p-6 text-sm text-muted-foreground">Không tải được dữ liệu lần khám.</p>;
  return <Form encounterId={encounterId} draft={draft} onDone={onDone} generated={generated} reportStale={reportStale} sourceSections={sourceSections} initialDraft={initialDraft} draftRef={draftRef} onEdited={onEdited} />;
}

export function EncounterFinalizeDialog({ encounterId, onClose }: { encounterId: string; onClose: () => void }) {
  const { data: draft, isLoading, isError } = useEncounterDraft(encounterId);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[90vh] max-w-5xl flex-col gap-0 overflow-hidden p-0 sm:max-w-5xl">
        <DialogHeader className="border-b border-border px-6 py-4 text-left">
          <DialogTitle className="font-serif text-xl">Kết luận</DialogTitle>
          <DialogDescription className="text-xs">
            Chẩn đoán, biện luận và mô tả khám là bắt buộc. Khi lưu, hệ thống đọc mô tả và chuyển thành dữ kiện; mọi dữ kiện (giữ nguyên và mới) đều ở trạng thái đã xác nhận, dữ kiện bị bỏ không được đưa vào báo cáo. Phiếu đã lưu không sửa được.
          </DialogDescription>
        </DialogHeader>
        {isLoading ? (
          <div className="space-y-3 p-6">
            <Skeleton className="h-24 w-full rounded-xl" />
            <Skeleton className="h-24 w-full rounded-xl" />
          </div>
        ) : isError || !draft ? (
          <p className="p-6 text-sm text-muted-foreground">Không tải được dữ liệu lần khám.</p>
        ) : (
          <Form encounterId={encounterId} draft={draft} onDone={onClose} />
        )}
      </DialogContent>
    </Dialog>
  );
}
