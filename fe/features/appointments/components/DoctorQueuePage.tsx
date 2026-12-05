"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { CheckCircle2, Inbox, Loader2, Play, Search, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { doctorPaths } from "@/features/doctor/routes";
import { cn } from "@/lib/utils";
import { compareQueue, currentShift, formatClock, inShift, queueNumbers, shiftRange, shiftsOf, shortCode } from "../constants";
import { useAppointmentAction, useDoctorAppointments } from "../hooks";
import type { DoctorAppointment } from "../types";
import { toDateInput } from "./ReceptionPage";
import { StatusBadge } from "./StatusBadge";

type Filter = "all" | "checked_in" | "in_progress" | "done";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "checked_in", label: "Chờ tiếp nhận" },
  { id: "in_progress", label: "Đang khám" },
  { id: "done", label: "Đã khám xong" },
];
// chỉ bệnh nhân đã đến quầy (đã check-in trở đi) mới vào hàng chờ của bác sĩ
const IN_QUEUE = new Set(["checked_in", "in_progress", "done"]);

function age(dob: string): string {
  const d = new Date(dob);
  return Number.isNaN(d.getTime()) ? "?" : String(Math.floor((Date.now() - d.getTime()) / (365.25 * 24 * 3600 * 1000)));
}

function StatCard({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div className="rounded-xl border border-border bg-card px-4 py-3">
      <p className={cn("text-xs font-medium text-muted-foreground", tone)}>{label}</p>
      <p className={cn("mt-1 font-serif text-2xl font-bold tabular-nums text-foreground", tone)}>{value}</p>
    </div>
  );
}

function QueueRow({ a, queueNo, onOpen }: { a: DoctorAppointment; queueNo?: number; onOpen: () => void }) {
  const act = useAppointmentAction(a.id);
  const p = a.patient;
  return (
    <li className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card px-4 py-3 transition-colors hover:border-brand/60">
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          {queueNo && <span className="rounded-md bg-brand px-1.5 py-0.5 font-mono font-semibold tabular-nums text-brand-foreground">STT {queueNo}</span>}
          {a.checkedInAt && <span className="font-mono tabular-nums text-muted-foreground">Check-in {formatClock(a.checkedInAt)}</span>}
          <span className="font-mono text-muted-foreground">{shortCode(a.id)}</span>
          <StatusBadge status={a.status} />
          {p.allergies && (
            <span className="inline-flex items-center gap-1 rounded-md bg-destructive/10 px-1.5 py-0.5 font-medium text-destructive">
              <TriangleAlert className="size-3" /> Lưu ý dị ứng
            </span>
          )}
        </div>
        <p className="font-semibold text-foreground">
          {p.fullName}
          <span className="ml-2 text-xs font-normal text-muted-foreground">
            {p.gender === "female" ? "Nữ" : "Nam"} · {age(p.dob)} tuổi{p.phone ? ` · ${p.phone}` : ""}
          </span>
        </p>
        {a.reason && <p className="line-clamp-1 text-xs text-muted-foreground">{a.reason.split("\n")[0]}</p>}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <Button variant="outline" size="sm" onClick={onOpen}>
          Xem chi tiết
        </Button>
        {a.status === "checked_in" && (
          <Button variant="brand" size="sm" disabled={act.isPending} onClick={() => act.mutate({ kind: "start" }, { onSuccess: onOpen })}>
            {act.isPending ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />} Tiếp nhận khám
          </Button>
        )}
        {a.status === "in_progress" && (
          <Button variant="outline" size="sm" onClick={onOpen} className="border-brand text-brand">
            <CheckCircle2 className="size-4" /> Hoàn thành khám
          </Button>
        )}
      </div>
    </li>
  );
}

// Hàng chờ của bác sĩ trong một ca hôm nay: xếp theo giờ check-in (FIFO); bác sĩ vẫn tiếp nhận bất kỳ ai đã check-in
export function DoctorQueuePage() {
  const today = toDateInput(new Date());
  const [shift, setShift] = useState(() => currentShift(today));
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const { data: all = [], isLoading } = useDoctorAppointments();
  const router = useRouter();

  const inThisShift = all.filter((a) => IN_QUEUE.has(a.status) && inShift(a.scheduledAt, shift)).sort(compareQueue);
  const queue = queueNumbers(inThisShift);
  const q = query.trim().toLowerCase();
  const shown = inThisShift.filter(
    (a) => (filter === "all" || a.status === filter) && (!q || `${a.patient.fullName} ${a.patient.phone ?? ""} ${shortCode(a.id)}`.toLowerCase().includes(q))
  );
  const count = (s: Filter) => inThisShift.filter((a) => a.status === s).length;
  const dayLabel = new Date().toLocaleDateString("vi-VN", { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" });

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-wide text-muted-foreground">
            {dayLabel} · Ca {shiftRange(shift)}
          </p>
          <h1 className="font-serif text-2xl font-bold tracking-tight text-foreground">Tiếp nhận khám bệnh trong ca</h1>
          <p className="text-xs text-muted-foreground">Danh sách bệnh nhân đã check-in tại quầy lễ tân. Bác sĩ chọn tiếp nhận để mở màn hình chi tiết khám bệnh.</p>
        </div>
        <Select value={shift} onValueChange={setShift}>
          <SelectTrigger className="w-44" aria-label="Chọn ca">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {shiftsOf(today).map((s) => (
              <SelectItem key={s} value={s}>
                Ca {shiftRange(s)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard label="Đã check-in · Chờ tiếp nhận" value={count("checked_in")} tone="text-coral" />
        <StatCard label="Đang khám" value={count("in_progress")} />
        <StatCard label="Đã khám xong trong ca" value={count("done")} />
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card p-3">
        <div className="relative min-w-60 flex-1">
          <Search className="absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-outline" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Tìm mã hẹn, họ tên, số điện thoại" className="pl-8" aria-label="Tìm bệnh nhân" />
        </div>
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Lọc theo trạng thái">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              role="radio"
              aria-checked={filter === f.id}
              onClick={() => setFilter(f.id)}
              className={cn(
                "rounded-full border px-3 py-1 text-xs font-medium transition-colors",
                filter === f.id ? "border-brand bg-brand-tint text-brand-tint-foreground" : "border-border text-muted-foreground hover:border-brand hover:text-brand"
              )}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      <section className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
        <div className="flex items-baseline justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-foreground">Danh sách bệnh nhân trong ca</h2>
            <p className="text-[11px] text-muted-foreground">Thứ tự theo giờ check-in. Bấm &quot;Tiếp nhận khám&quot; hoặc &quot;Xem chi tiết&quot; để mở hồ sơ khám.</p>
          </div>
          <span className="shrink-0 text-xs text-muted-foreground">{shown.length} bệnh nhân</span>
        </div>
        {isLoading ? (
          <Skeleton className="h-40 rounded-xl" />
        ) : shown.length === 0 ? (
          <div className="flex flex-col items-center rounded-xl border border-dashed border-border py-12 text-center text-muted-foreground">
            <Inbox className="mb-2 size-8 opacity-30" />
            <p className="text-sm">{inThisShift.length === 0 ? "Chưa có bệnh nhân check-in trong ca này." : "Không có bệnh nhân khớp bộ lọc."}</p>
          </div>
        ) : (
          // danh sách cuộn riêng để thanh lọc luôn trong tầm nhìn khi ca đông
          <ul className="flex max-h-[calc(100dvh-24rem)] min-h-64 flex-col gap-2 overflow-y-auto pr-1">
            {shown.map((a) => (
              <QueueRow key={a.id} a={a} queueNo={queue.get(a.id)} onOpen={() => router.push(doctorPaths.caseDetail(a.id))} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
