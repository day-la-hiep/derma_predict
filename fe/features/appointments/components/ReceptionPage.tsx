"use client";

import { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Inbox, Loader2, LogIn } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useReceptionAction, useReceptionAppointments } from "../hooks";
import { StatusBadge } from "./StatusBadge";

function toDateInput(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function time(iso: string): string {
  return new Date(iso).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}

// Lễ tân chỉ thấy thông tin hành chính (tên, tuổi, SĐT, bác sĩ, giờ hẹn); mô tả bệnh và gợi ý AI không trả về khu này
export function ReceptionPage() {
  const [day, setDay] = useState(() => toDateInput(new Date()));
  // đầu ngày theo giờ máy lễ tân; backend lấy 24 giờ kể từ mốc này
  const start = useMemo(() => new Date(`${day}T00:00:00`).toISOString(), [day]);
  const { data: list = [], isLoading } = useReceptionAppointments(start);
  const act = useReceptionAction();

  const shift = (days: number) => {
    const d = new Date(`${day}T00:00:00`);
    d.setDate(d.getDate() + days);
    setDay(toDateInput(d));
  };

  return (
    <div className="mx-auto w-full max-w-5xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-serif text-2xl font-bold tracking-tight text-foreground">Lịch khám</h1>
          <p className="text-xs text-muted-foreground">Lịch đã được bác sĩ xác nhận. Check-in khi bệnh nhân có mặt để bác sĩ bắt đầu khám.</p>
        </div>
        <div className="flex items-center gap-1">
          <Button size="iconSm" variant="ghost" onClick={() => shift(-1)} aria-label="Ngày trước">
            <ChevronLeft className="size-4" />
          </Button>
          <Input type="date" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} className="w-40" aria-label="Ngày" />
          <Button size="iconSm" variant="ghost" onClick={() => shift(1)} aria-label="Ngày sau">
            <ChevronRight className="size-4" />
          </Button>
        </div>
      </div>

      {isLoading ? (
        <p className="text-xs text-muted-foreground">Đang tải…</p>
      ) : list.length === 0 ? (
        <div className="flex flex-col items-center rounded-xl border border-dashed border-border py-16 text-center text-muted-foreground">
          <Inbox className="mb-2 size-8 opacity-30" />
          <p className="text-sm">Không có lịch đã xác nhận trong ngày này.</p>
        </div>
      ) : (
        <ul className="divide-y divide-border rounded-xl border border-border bg-card">
          {list.map((a) => {
            const busy = act.isPending && act.variables?.id === a.id;
            return (
              <li key={a.id} className="flex flex-wrap items-center gap-4 px-4 py-3">
                <span className="w-14 font-mono text-sm font-semibold text-foreground">{time(a.scheduledAt)}</span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-foreground">{a.patient.fullName}</p>
                  <p className="truncate text-[11px] text-muted-foreground">
                    {a.patient.gender === "female" ? "Nữ" : "Nam"} · {a.patient.dob}
                    {a.patient.phone ? ` · ${a.patient.phone}` : ""} · {a.doctorName ?? "Chưa có bác sĩ"}
                  </p>
                </div>
                <StatusBadge status={a.status} />
                {a.status === "confirmed" && (
                  <div className="flex items-center gap-1">
                    <Button size="sm" variant="brand" disabled={busy} onClick={() => act.mutate({ id: a.id, action: "check-in" })} className="rounded-xl">
                      {busy ? <Loader2 className="size-4 animate-spin" /> : <LogIn className="size-4" />} Check-in
                    </Button>
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => act.mutate({ id: a.id, action: "no-show" })} className="text-muted-foreground">
                      Không đến
                    </Button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
