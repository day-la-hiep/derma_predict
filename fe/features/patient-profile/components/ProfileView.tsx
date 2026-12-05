"use client";

import { useState } from "react";
import { ArrowLeft, BadgeCheck, CalendarDays, ChevronRight, Loader2, Pencil, Plus, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Hint, HintIcon } from "@/components/ui/hint";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn, formatDate, formatDateTime } from "@/lib/utils";
import { ReasonDialog } from "@/features/appointments/components/ReasonDialog";
import { StatusBadge } from "@/features/appointments/components/StatusBadge";
import { formatShift, PATIENT_CANCEL_REASONS } from "@/features/appointments/constants";
import { useCancelMyAppointment, useMyAppointments } from "@/features/appointments/hooks";
import { FollowupButton } from "@/features/followup";
import type { Appointment, AppointmentStatus } from "@/features/appointments/types";
import { EMPTY_PROFILE, FACT_TYPE_LABELS, GENDER_LABELS, HINTS, RELATIONSHIP_LABELS } from "../constants";
import { useActiveProfile, useFinalizeReports, useProfileActions, useProfiles } from "../hooks";
import type {
  FinalizeReport,
  Gender,
  LongTermFactType,
  PatientProfile,
  PatientProfileInput,
  ProfileFactInput,
  ProfileRelationship,
} from "../types";

function age(dob: string): number | null {
  const d = new Date(dob);
  if (Number.isNaN(d.getTime())) return null;
  const now = new Date();
  return now.getFullYear() - d.getFullYear() - (now < new Date(now.getFullYear(), d.getMonth(), d.getDate()) ? 1 : 0);
}

function toInput(p: PatientProfile): PatientProfileInput {
  return {
    full_name: p.full_name,
    dob: p.dob,
    gender: p.gender,
    relationship: p.relationship,
    phone: p.phone,
    long_term_facts: p.long_term_facts.map(({ fact_type, label, detail }) => ({ fact_type, label, detail })),
  };
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="flex items-center gap-1 text-xs font-medium text-muted-foreground">
        {label}
        {hint && <HintIcon content={hint} />}
      </span>
      {children}
    </label>
  );
}

function FactsEditor({
  facts,
  verified,
  onChange,
}: {
  facts: ProfileFactInput[];
  verified: Set<string>;
  onChange: (facts: ProfileFactInput[]) => void;
}) {
  const patch = (i: number, value: Partial<ProfileFactInput>) =>
    onChange(facts.map((f, j) => (j === i ? { ...f, ...value } : f)));
  return (
    <div className="flex flex-col gap-1.5">
      <span className="flex items-center gap-1 text-xs font-medium text-muted-foreground">
        Dị ứng · tiền sử · thuốc đang dùng
        <HintIcon content={HINTS.facts} />
      </span>
      {facts.length === 0 && <p className="text-xs text-muted-foreground/80">Chưa có thông tin.</p>}
      {facts.map((f, i) => (
        <div key={i} className="flex items-center gap-2">
          <Select value={f.fact_type} onValueChange={(v) => patch(i, { fact_type: v as LongTermFactType })}>
            <SelectTrigger className="w-36 shrink-0"><SelectValue /></SelectTrigger>
            <SelectContent position="popper" side="bottom" align="start">
              {Object.entries(FACT_TYPE_LABELS).map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}
            </SelectContent>
          </Select>
          <Input value={f.label} onChange={(e) => patch(i, { label: e.target.value })} placeholder="Ví dụ: penicillin" />
          <Input value={f.detail} onChange={(e) => patch(i, { detail: e.target.value })} placeholder="Chi tiết (không bắt buộc)" />
          {verified.has(`${f.fact_type}:${f.label.trim().toLowerCase()}`) && (
            <Hint content="Bác sĩ đã xác nhận khi khám">
              <BadgeCheck className="size-4 shrink-0 text-brand" />
            </Hint>
          )}
          <Button type="button" variant="ghost" size="iconSm" aria-label="Xoá dòng" onClick={() => onChange(facts.filter((_, j) => j !== i))}>
            <X className="size-4 text-muted-foreground" />
          </Button>
        </div>
      ))}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="self-start"
        onClick={() => onChange([...facts, { fact_type: "allergy", label: "", detail: "" }])}
      >
        <Plus className="size-4" /> Thêm dòng
      </Button>
    </div>
  );
}

function ProfileForm({ profile, onDone }: { profile: PatientProfile | null; onDone: (saved: PatientProfile) => void }) {
  const { create, update } = useProfileActions();
  // nơi gọi đặt `key` theo id hồ sơ nên đổi hồ sơ là dựng lại form, không cần đồng bộ state bằng effect
  const [form, setForm] = useState<PatientProfileInput>(profile ? toInput(profile) : EMPTY_PROFILE);

  const set = <K extends keyof PatientProfileInput>(key: K, value: PatientProfileInput[K]) =>
    setForm((f) => ({ ...f, [key]: value }));
  const saving = create.isPending || update.isPending;
  const valid = form.full_name.trim() && form.dob;

  const verified = new Set(
    (profile?.long_term_facts ?? []).filter((f) => f.verified_at).map((f) => `${f.fact_type}:${f.label.toLowerCase()}`)
  );

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const body = {
      ...form,
      full_name: form.full_name.trim(),
      phone: form.phone?.trim() || null,
      long_term_facts: form.long_term_facts
        .map((f) => ({ ...f, label: f.label.trim(), detail: f.detail.trim() }))
        .filter((f) => f.label),
    };
    const onSuccess = (saved: PatientProfile) => {
      toast.success(profile ? "Đã lưu" : "Đã thêm hồ sơ");
      onDone(saved);
    };
    if (profile) update.mutate({ id: profile.id, body }, { onSuccess });
    else create.mutate(body, { onSuccess });
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Họ tên">
          <Input value={form.full_name} onChange={(e) => set("full_name", e.target.value)} placeholder="Họ và tên" />
        </Field>
        <Field label="Ngày sinh">
          <Input type="date" value={form.dob} onChange={(e) => set("dob", e.target.value)} />
        </Field>
        <Field label="Giới tính">
          <Select value={form.gender} onValueChange={(v) => set("gender", v as Gender)}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent position="popper" side="bottom" align="start">
              {Object.entries(GENDER_LABELS).map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Quan hệ">
          <Select value={form.relationship} onValueChange={(v) => set("relationship", v as ProfileRelationship)}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent position="popper" side="bottom" align="start">
              {Object.entries(RELATIONSHIP_LABELS).map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Số điện thoại">
          <Input value={form.phone ?? ""} onChange={(e) => set("phone", e.target.value)} placeholder="Không bắt buộc" />
        </Field>
      </div>
      <FactsEditor facts={form.long_term_facts} verified={verified} onChange={(v) => set("long_term_facts", v)} />
      <div className="flex justify-end">
        <Button type="submit" variant="brand" disabled={!valid || saving}>
          {saving && <Loader2 className="size-4 animate-spin" />}
          {profile ? "Lưu" : "Thêm"}
        </Button>
      </div>
    </form>
  );
}

type Visit = { key: string; at: string; appointment: Appointment | null; report: FinalizeReport | null };
type VisitFilter = "all" | "upcoming" | "done";
const UPCOMING: AppointmentStatus[] = ["requested", "confirmed", "checked_in", "in_progress"];
const VISIT_FILTERS: { id: VisitFilter; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "upcoming", label: "Sắp tới" },
  { id: "done", label: "Đã khám" },
];

// Gộp lịch hẹn với báo cáo kết luận theo lần khám; báo cáo cũ từ phiên tư vấn chat không có lịch thì đứng riêng
function buildVisits(appointments: Appointment[], reports: FinalizeReport[]): Visit[] {
  const byEncounter = new Map(reports.filter((r) => r.encounter_id).map((r) => [r.encounter_id, r]));
  const visits: Visit[] = appointments.map((a) => ({
    key: a.id,
    at: a.scheduledAt,
    appointment: a,
    report: (a.encounterId && byEncounter.get(a.encounterId)) || null,
  }));
  const linked = new Set(visits.map((v) => v.report?.id).filter(Boolean));
  for (const r of reports) {
    if (!linked.has(r.id)) visits.push({ key: r.id, at: r.created_at, appointment: null, report: r });
  }
  return visits.sort((x, y) => y.at.localeCompare(x.at));
}

function visitTitle(v: Visit): string {
  if (v.report) return v.report.diagnosis;
  if (v.appointment?.bodySiteLabel) return v.appointment.bodySiteLabel;
  return v.appointment?.reason.split("\n")[0] || "Lượt khám";
}

function VisitStatus({ v }: { v: Visit }) {
  if (v.appointment) return <StatusBadge status={v.appointment.status} />;
  return <span className="text-xs font-medium text-muted-foreground">Tư vấn</span>;
}

function InfoTile({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl bg-muted/50 px-3 py-2.5">
      <p className="text-[11px] text-muted-foreground">{label}</p>
      <div className="mt-0.5 text-xs font-medium text-foreground">{children}</div>
    </div>
  );
}

function ProfileHeader({ profile, onBook, onEdit }: { profile: PatientProfile; onBook: () => void; onEdit: () => void }) {
  const years = age(profile.dob);
  const initials = profile.full_name.split(" ").filter(Boolean).slice(-2).map((w) => w[0]).join("").toUpperCase();
  return (
    <section className="flex flex-col gap-4 rounded-xl border border-border p-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="flex size-12 shrink-0 items-center justify-center rounded-full bg-brand/15 text-sm font-semibold text-brand">{initials}</span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline gap-2">
            <h2 className="truncate font-serif text-lg font-semibold text-foreground">{profile.full_name}</h2>
            <span className="text-xs text-muted-foreground">{RELATIONSHIP_LABELS[profile.relationship]}</span>
          </div>
          <p className="text-xs text-muted-foreground">
            {GENDER_LABELS[profile.gender]} · Sinh ngày {formatDate(profile.dob)}
            {years !== null && ` (${years} tuổi)`}
            {profile.phone && ` · ${profile.phone}`}
          </p>
        </div>
        <Button variant="ghost" size="sm" onClick={onEdit}>
          <Pencil className="size-4" /> Sửa hồ sơ
        </Button>
        <Button variant="brand" size="sm" onClick={onBook} className="rounded-xl">
          <CalendarDays className="size-4" /> Đặt lịch cho hồ sơ này
        </Button>
      </div>
      <div className="grid gap-2 sm:grid-cols-3">
        {(Object.keys(FACT_TYPE_LABELS) as LongTermFactType[]).map((t) => {
          const facts = profile.long_term_facts.filter((f) => f.fact_type === t);
          return (
            <InfoTile key={t} label={FACT_TYPE_LABELS[t]}>
              {facts.length === 0 ? (
                <span className="font-normal text-muted-foreground">Chưa ghi</span>
              ) : (
                <span className="flex flex-wrap items-center gap-x-1">
                  {facts.map((f, i) => (
                    <span key={f.id} className="inline-flex items-center gap-0.5">
                      {f.label}
                      {f.verified_at && <BadgeCheck className="size-3.5 text-brand" aria-label="Bác sĩ đã xác nhận" />}
                      {i < facts.length - 1 && ","}
                    </span>
                  ))}
                </span>
              )}
            </InfoTile>
          );
        })}
      </div>
    </section>
  );
}

function VisitDetail({ v, onBook }: { v: Visit; onBook: () => void }) {
  const a = v.appointment;
  const r = v.report;
  const cancel = useCancelMyAppointment();
  const [cancelling, setCancelling] = useState(false);
  const cancellable = a?.status === "requested" || a?.status === "confirmed";
  return (
    <div className="flex flex-col gap-4">
      <div className="space-y-1">
        <div className="flex items-center justify-between gap-2">
          <VisitStatus v={v} />
          <div className="flex items-center gap-1">
            {a?.encounterId && <FollowupButton encounterId={a.encounterId} role="patient" />}
            {cancellable && (
              <Button size="sm" variant="ghost" disabled={cancel.isPending} onClick={() => setCancelling(true)} className="text-muted-foreground">
                Huỷ lịch
              </Button>
            )}
          </div>
        </div>
        <h3 className="font-serif text-base font-semibold text-foreground">{visitTitle(v)}</h3>
        <p className="font-mono text-xs text-muted-foreground">{v.appointment ? formatShift(v.at) : formatDateTime(v.at)}</p>
      </div>
      <InfoTile label="Bác sĩ phụ trách">{a?.doctorName ?? r?.doctor_name ?? "Chưa có"}</InfoTile>
      {a && (
        <div className="space-y-1.5">
          <p className="text-xs font-medium text-muted-foreground">Mô tả ban đầu trước khi khám</p>
          <p className="whitespace-pre-line rounded-xl border border-border px-3 py-2.5 text-xs leading-relaxed text-foreground">{a.reason || "Không có mô tả."}</p>
        </div>
      )}
      {a?.cancelReason && (
        <div className="space-y-1.5">
          <p className="text-xs font-medium text-muted-foreground">Lý do huỷ</p>
          <p className="text-xs text-foreground">{a.cancelReason}</p>
        </div>
      )}
      <div className="space-y-1.5">
        <p className="flex items-center gap-1 text-xs font-medium text-muted-foreground">
          Kết luận của bác sĩ <HintIcon content={HINTS.reports} />
        </p>
        {r ? (
          <div className="rounded-xl border border-border px-3 py-2.5">
            <p className="text-sm font-medium text-foreground">{r.diagnosis}</p>
            {r.notes && <p className="mt-1.5 whitespace-pre-line text-xs leading-relaxed text-muted-foreground">{r.notes}</p>}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">Chưa có kết luận.</p>
        )}
      </div>
      {r && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl bg-brand-tint px-3 py-2.5">
          <p className="min-w-0 flex-1 text-xs text-foreground">Cần tái khám để bác sĩ đánh giá lại?</p>
          <Button variant="brand" size="sm" onClick={onBook} className="rounded-xl">
            <CalendarDays className="size-4" /> Đặt lịch tái khám
          </Button>
        </div>
      )}
      {cancelling && a && (
        <ReasonDialog
          title="Huỷ lịch"
          options={PATIENT_CANCEL_REASONS}
          onClose={() => setCancelling(false)}
          onSubmit={(reason) => cancel.mutate({ id: a.id, reason })}
        />
      )}
    </div>
  );
}

function Visits({ profileId, onBook }: { profileId: string; onBook: () => void }) {
  const { data: appointments = [], isLoading: loadingAppointments } = useMyAppointments();
  const { data: reports = [], isLoading: loadingReports, error } = useFinalizeReports(profileId);
  const [filter, setFilter] = useState<VisitFilter>("all");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);

  const visits = buildVisits(
    appointments.filter((a) => a.patientProfileId === profileId),
    reports
  );
  const shown = visits.filter((v) => {
    if (filter === "upcoming") return !!v.appointment && UPCOMING.includes(v.appointment.status);
    if (filter === "done") return !!v.report || v.appointment?.status === "done";
    return true;
  });
  const selected = shown.find((v) => v.key === selectedKey) ?? shown[0] ?? null;

  return (
    <div className="grid min-h-0 gap-4 md:grid-cols-[18rem_1fr]">
      <section className="flex flex-col gap-3 rounded-xl border border-border p-3">
        <div>
          <h3 className="text-sm font-semibold text-foreground">Danh sách lượt khám</h3>
          <p className="text-[11px] text-muted-foreground">Bấm vào từng lượt để xem chi tiết</p>
        </div>
        <div className="flex gap-1 rounded-lg bg-muted p-1">
          {VISIT_FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setFilter(f.id)}
              className={cn(
                "flex-1 rounded-md px-2 py-1 text-xs font-medium transition-colors",
                filter === f.id ? "bg-background text-foreground shadow-xs" : "text-muted-foreground"
              )}
            >
              {f.label}
            </button>
          ))}
        </div>
        {(loadingAppointments || loadingReports) && <p className="text-xs text-muted-foreground">Đang tải…</p>}
        {error && <p className="text-xs text-destructive">Không tải được báo cáo kết luận.</p>}
        {!loadingAppointments && !loadingReports && shown.length === 0 && <p className="text-xs text-muted-foreground">Chưa có lượt khám.</p>}
        <ul className="flex flex-col gap-2">
          {shown.map((v) => (
            <li key={v.key}>
              <button
                type="button"
                onClick={() => setSelectedKey(v.key)}
                className={cn(
                  "flex w-full flex-col gap-1 rounded-xl border px-3 py-2.5 text-left transition-colors",
                  v.key === selected?.key ? "border-brand/40 bg-brand/10" : "border-border hover:bg-muted/70"
                )}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-muted-foreground">{v.appointment ? formatShift(v.at) : formatDateTime(v.at)}</span>
                  <VisitStatus v={v} />
                </span>
                <span className="line-clamp-2 text-xs font-medium text-foreground">{visitTitle(v)}</span>
                <span className="flex items-center justify-between text-[11px] text-muted-foreground">
                  {v.appointment?.doctorName ?? v.report?.doctor_name ?? "Chưa có bác sĩ"}
                  <ChevronRight className="size-3.5" />
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
      <section className="rounded-xl border border-border p-4">
        {selected ? <VisitDetail v={selected} onBook={onBook} /> : <p className="text-xs text-muted-foreground">Chọn một lượt khám để xem chi tiết.</p>}
      </section>
    </div>
  );
}

// Màn riêng trong khu vực nội dung chính (không phải Dialog) — thay cho `MessageList`/`ChatInput` khi đang xem Hồ sơ.
export function ProfileView({ onBack, onBook }: { onBack: () => void; onBook: () => void }) {
  const { data: profiles = [], isLoading } = useProfiles();
  const { activeProfile, setActiveProfileId } = useActiveProfile();
  const { remove } = useProfileActions();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mode, setMode] = useState<"view" | "edit" | "create">("view");

  // chưa chọn (hoặc hồ sơ vừa bị xoá) thì hiện hồ sơ đang dùng, ví dụ hồ sơ vừa đặt lịch
  const selected = profiles.find((p) => p.id === selectedId) ?? activeProfile ?? profiles[0] ?? null;
  // đặt lịch dùng hồ sơ đang chọn của toàn khu bệnh nhân
  const book = () => {
    if (!selected) return;
    setActiveProfileId(selected.id);
    onBook();
  };

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col bg-background">
      <header className="flex shrink-0 items-center gap-3 border-b border-border/80 bg-background/80 px-4 py-3 backdrop-blur-md">
        <Button variant="ghost" size="iconSm" onClick={onBack} aria-label="Quay lại chat" className="rounded-lg text-muted-foreground hover:text-foreground">
          <ArrowLeft className="size-4" />
        </Button>
        <h1 className="font-serif text-sm font-semibold tracking-tight text-foreground">Hồ sơ</h1>
      </header>
      <div className="mx-auto flex w-full min-h-0 max-w-5xl flex-1 flex-col gap-4 overflow-y-auto p-6">
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border px-3 py-2">
          <span className="text-xs font-medium text-muted-foreground">Hồ sơ đang xem</span>
          <Select
            value={selected?.id ?? ""}
            onValueChange={(id) => {
              setSelectedId(id);
              setMode("view");
            }}
          >
            <SelectTrigger className="w-64" aria-label="Chọn hồ sơ">
              <SelectValue placeholder={isLoading ? "Đang tải…" : "Chọn hồ sơ"} />
            </SelectTrigger>
            <SelectContent position="popper" side="bottom" align="start">
              {profiles.map((p) => (
                <SelectItem key={p.id} value={p.id}>
                  {p.full_name} · {RELATIONSHIP_LABELS[p.relationship]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <span className="text-[11px] text-muted-foreground">{profiles.length} hồ sơ</span>
          <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setMode("create")}>
            <Plus className="size-4" /> Thêm hồ sơ
          </Button>
        </div>

        {mode === "create" ? (
          <section className="flex flex-col gap-3 rounded-xl border border-border p-4">
            <h2 className="text-sm font-semibold text-foreground">Thêm hồ sơ</h2>
            <ProfileForm
              key="new"
              profile={null}
              onDone={(p) => {
                setSelectedId(p.id);
                setMode("view");
              }}
            />
            <Button variant="ghost" size="sm" className="self-start" onClick={() => setMode("view")}>
              Huỷ
            </Button>
          </section>
        ) : selected && mode === "edit" ? (
          <section className="flex flex-col gap-3 rounded-xl border border-border p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-foreground">Sửa hồ sơ</h2>
              <div className="flex items-center gap-1">
                <Hint content={HINTS.delete}>
                  <Button
                    variant="ghost"
                    size="iconSm"
                    aria-label="Xoá hồ sơ"
                    disabled={remove.isPending}
                    onClick={() => {
                      if (window.confirm(`Xoá hồ sơ "${selected.full_name}"?`))
                        remove.mutate(selected.id, {
                          onSuccess: () => {
                            setSelectedId(null);
                            setMode("view");
                          },
                        });
                    }}
                  >
                    <Trash2 className="size-4 text-muted-foreground" />
                  </Button>
                </Hint>
                <Button variant="ghost" size="sm" onClick={() => setMode("view")}>
                  Đóng
                </Button>
              </div>
            </div>
            <ProfileForm key={selected.id} profile={selected} onDone={() => setMode("view")} />
          </section>
        ) : selected ? (
          <>
            <ProfileHeader profile={selected} onBook={book} onEdit={() => setMode("edit")} />
            <Visits key={selected.id} profileId={selected.id} onBook={book} />
          </>
        ) : null}
      </div>
    </div>
  );
}
