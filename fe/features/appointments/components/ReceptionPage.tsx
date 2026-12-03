"use client";

import { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Inbox, Loader2, LogIn, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { compareQueue, formatClock, queueNumbers, shiftRange, shortCode } from "../constants";
import { useReceptionAction, useReceptionAppointments } from "../hooks";
import type { AppointmentStatus, DoctorAppointment } from "../types";
import { StatusBadge } from "./StatusBadge";

type Filter = "all" | AppointmentStatus;
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "confirmed", label: "Chờ check-in" },
  { id: "checked_in", label: "Đã check-in" },
  { id: "in_progress", label: "Đang khám" },
  { id: "done", label: "Hoàn thành" },
  { id: "no_show", label: "Vắng mặt" },
];
const ALL_DOCTORS = "__all__";

const pad = (n: number) => String(n).padStart(2, "0");
export const toDateInput = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;


function age(dob: string): number | null {
  const d = new Date(dob);
  if (Number.isNaN(d.getTime())) return null;
  const now = new Date();
  return now.getFullYear() - d.getFullYear() - (now < new Date(now.getFullYear(), d.getMonth(), d.getDate()) ? 1 : 0);
}

function StatCard({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div className="rounded-xl border border-border bg-card px-4 py-3">
      <p className={cn("text-xs font-medium text-muted-foreground", tone)}>{label}</p>
      <p className={cn("mt-1 font-serif text-2xl font-bold tabular-nums text-foreground", tone)}>{value}</p>
    </div>
  );
}

function Detail({ a, queueNo, busy, onAction }: { a: DoctorAppointment; queueNo?: number; busy: boolean; onAction: () => void }) {
  const years = age(a.patient.dob);
  const canCheckIn = a.status === "confirmed";
  return (
    <div className="flex flex-col gap-4">
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-muted-foreground">{shortCode(a.id)}</span>
          <StatusBadge status={a.status} />
        </div>
        <h2 className="font-serif text-xl font-bold text-foreground">{a.patient.fullName}</h2>
        <p className="text-xs text-muted-foreground">
          {a.patient.gender === "female" ? "Nữ" : "Nam"} · {a.patient.dob}
          {years !== null && ` (${years} tuổi)`}
          {a.patient.phone ? ` · ${a.patient.phone}` : ""}
        </p>
      </div>
      <div className="grid gap-3 rounded-xl border border-border bg-secondary p-3 sm:grid-cols-2">
        <div>
          <p className="text-[11px] text-muted-foreground">Ca khám</p>
          <p className="font-mono text-sm font-semibold tabular-nums text-foreground">{shiftRange(a.scheduledAt)}</p>
        </div>
        <div>
          <p className="text-[11px] text-muted-foreground">Bác sĩ phụ trách</p>
          <p className="text-sm font-semibold text-foreground">{a.doctorName ?? "Chưa có bác sĩ"}</p>
        </div>
        {queueNo && a.checkedInAt && (
          <>
            <div>
              <p className="text-[11px] text-muted-foreground">Số thứ tự trong ca</p>
              <p className="font-serif text-2xl font-bold tabular-nums text-brand">{queueNo}</p>
            </div>
            <div>
              <p className="text-[11px] text-muted-foreground">Check-in lúc</p>
              <p className="font-mono text-sm font-semibold tabular-nums text-foreground">{formatClock(a.checkedInAt)}</p>
            </div>
          </>
        )}
      </div>
      <p className="rounded-xl bg-muted/60 px-3 py-2 text-[11px] text-muted-foreground">
        Mô tả bệnh và gợi ý AI chỉ bác sĩ xem. Lễ tân đối chiếu họ tên, ngày sinh và số điện thoại khi khách đến.
      </p>
      {canCheckIn && (
        <Button variant="brand" size="lg" disabled={busy} onClick={onAction}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : <LogIn className="size-4" />} Xác nhận check-in
        </Button>
      )}
      {a.status === "confirmed" && <p className="text-[11px] text-muted-foreground">Hết ca mà chưa check-in, hệ thống tự ghi &quot;Vắng&quot;.</p>}
    </div>
  );
}

// Lễ tân chỉ thấy thông tin hành chính (tên, tuổi, SĐT, bác sĩ, giờ hẹn); mô tả bệnh và gợi ý AI không trả về khu này
export function ReceptionPage() {
  const [day, setDay] = useState(() => toDateInput(new Date()));
  // đầu ngày theo giờ máy lễ tân; backend lấy 24 giờ kể từ mốc này
  const start = useMemo(() => new Date(`${day}T00:00:00`).toISOString(), [day]);
  const { data: all = [], isLoading } = useReceptionAppointments(start);
  // lịch đã huỷ (và lịch "chờ" cũ trước V9) không cần check-in; xem ở màn tra cứu
  const list = all.filter((a) => a.status !== "requested" && a.status !== "cancelled").sort(compareQueue);
  const queue = queueNumbers(all);
  const act = useReceptionAction();
  const [query, setQuery] = useState("");
  const [doctor, setDoctor] = useState(ALL_DOCTORS);
  const [filter, setFilter] = useState<Filter>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const shift = (days: number) => {
    const d = new Date(`${day}T00:00:00`);
    d.setDate(d.getDate() + days);
    setDay(toDateInput(d));
    setSelectedId(null);
  };

  const doctors = [...new Set(list.map((a) => a.doctorName).filter((n): n is string => !!n))].sort();
  const q = query.trim().toLowerCase();
  const shown = list.filter((a) => {
    if (filter !== "all" && a.status !== filter) return false;
    if (doctor !== ALL_DOCTORS && a.doctorName !== doctor) return false;
    if (!q) return true;
    return `${a.patient.fullName} ${a.patient.phone ?? ""} ${shortCode(a.id)}`.toLowerCase().includes(q);
  });
  const selected = shown.find((a) => a.id === selectedId) ?? shown[0] ?? null;
  const count = (...s: AppointmentStatus[]) => list.filter((a) => s.includes(a.status)).length;
  const dayLabel = new Date(`${day}T00:00:00`).toLocaleDateString("vi-VN", { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" });

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-wide text-muted-foreground">{dayLabel}</p>
          <h1 className="font-serif text-2xl font-bold tracking-tight text-foreground">Tiếp nhận & check-in</h1>
          <p className="text-xs text-muted-foreground">Đối chiếu khách đến khám với lịch hẹn và xác nhận check-in để bác sĩ bắt đầu khám.</p>
        </div>
        <div className="flex items-center gap-1">
          <Button size="iconSm" variant="ghost" onClick={() => shift(-1)} aria-label="Ngày trước">
            <ChevronLeft className="size-4" />
          </Button>
          <Input
            type="date"
            value={day}
            onChange={(e) => {
              if (!e.target.value) return;
              setDay(e.target.value);
              setSelectedId(null);
            }}
            className="w-40"
            aria-label="Ngày"
          />
          <Button size="iconSm" variant="ghost" onClick={() => shift(1)} aria-label="Ngày sau">
            <ChevronRight className="size-4" />
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Tổng lịch hẹn" value={list.length} />
        <StatCard label="Chờ check-in" value={count("confirmed")} tone="text-coral" />
        <StatCard label="Đã check-in · chờ khám" value={count("checked_in")} />
        <StatCard label="Đang khám & hoàn thành" value={count("in_progress", "done")} />
      </div>

      <div className="flex flex-col gap-3 rounded-xl border border-border bg-card p-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-60 flex-1">
            <Search className="absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-outline" />
            <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Tìm mã hẹn, họ tên, số điện thoại" className="pl-8" aria-label="Tìm lịch hẹn" />
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground">Bác sĩ</span>
            <Select value={doctor} onValueChange={setDoctor}>
              <SelectTrigger className="w-52" aria-label="Lọc theo bác sĩ">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL_DOCTORS}>Tất cả bác sĩ</SelectItem>
                {doctors.map((d) => (
                  <SelectItem key={d} value={d}>
                    {d}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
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

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <section className="flex flex-col gap-3 rounded-xl border border-border bg-card p-3">
          <div>
            <h2 className="text-sm font-semibold text-foreground">Danh sách lịch hẹn</h2>
            <p className="text-[11px] text-muted-foreground">Chọn một lịch hẹn để đối chiếu thông tin và check-in</p>
          </div>
          {isLoading ? (
            <p className="text-xs text-muted-foreground">Đang tải…</p>
          ) : shown.length === 0 ? (
            <div className="flex flex-col items-center rounded-xl border border-dashed border-border py-12 text-center text-muted-foreground">
              <Inbox className="mb-2 size-8 opacity-30" />
              <p className="text-sm">{list.length === 0 ? "Không có lịch hẹn trong ngày này." : "Không có lịch hẹn khớp bộ lọc."}</p>
            </div>
          ) : (
            // danh sách cuộn riêng để thanh lọc và khung chi tiết luôn trong tầm nhìn
            <ul className="flex max-h-[calc(100dvh-26rem)] min-h-64 flex-col gap-2 overflow-y-auto pr-1">
              {shown.map((a) => {
                const busy = act.isPending && act.variables === a.id;
                return (
                  <li key={a.id}>
                    <div
                      role="button"
                      tabIndex={0}
                      onClick={() => setSelectedId(a.id)}
                      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setSelectedId(a.id)}
                      aria-pressed={a.id === selected?.id}
                      className={cn(
                        "flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 transition-colors",
                        a.id === selected?.id ? "border-brand bg-brand-tint" : "border-border hover:border-brand/60"
                      )}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-semibold tabular-nums text-foreground">Ca {shiftRange(a.scheduledAt)}</span>
                          {queue.has(a.id) && (
                            <span className="rounded-md bg-brand px-1.5 py-0.5 font-mono text-[11px] font-semibold tabular-nums text-brand-foreground">STT {queue.get(a.id)}</span>
                          )}
                          <span className="font-mono text-[11px] text-muted-foreground">{shortCode(a.id)}</span>
                          <StatusBadge status={a.status} />
                        </div>
                        <p className="truncate text-sm font-semibold text-foreground">{a.patient.fullName}</p>
                        <p className="truncate text-[11px] text-muted-foreground">
                          {a.doctorName ?? "Chưa có bác sĩ"}
                          {a.patient.phone ? ` · ${a.patient.phone}` : ""}
                        </p>
                      </div>
                      {a.status === "confirmed" && (
                        <Button
                          size="sm"
                          variant="brand"
                          disabled={busy}
                          onClick={(e) => {
                            e.stopPropagation();
                            act.mutate(a.id);
                          }}
                        >
                          {busy ? <Loader2 className="size-4 animate-spin" /> : <LogIn className="size-4" />} Check-in
                        </Button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="rounded-xl border border-border bg-card p-4 lg:sticky lg:top-6 lg:max-h-[calc(100dvh-3rem)] lg:overflow-y-auto">
          {selected ? (
            <Detail
              a={selected}
              queueNo={queue.get(selected.id)}
              busy={act.isPending && act.variables === selected.id}
              onAction={() => act.mutate(selected.id)}
            />
          ) : (
            <p className="text-xs text-muted-foreground">Chọn một lịch hẹn để xem chi tiết.</p>
          )}
        </section>
      </div>
    </div>
  );
}
