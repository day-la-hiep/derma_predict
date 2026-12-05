"use client";

import { useState } from "react";
import { Filter, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, Pager } from "@/features/document-pipeline/components/bits";
import { cn } from "@/lib/utils";
import { APPOINTMENT_STATUS, shiftRange, shortCode } from "../constants";
import { useDoctors, useReceptionAppointments } from "../hooks";
import type { AppointmentStatus } from "../types";
import { toDateInput } from "./ReceptionPage";
import { StatusBadge } from "./StatusBadge";

const ALL = "__all__";
const MAX_DAYS = 100; // khớp giới hạn của API lễ tân
const PAGE_SIZE = 20;

const addDays = (day: string, n: number) => {
  const d = new Date(`${day}T00:00:00`);
  d.setDate(d.getDate() + n);
  return toDateInput(d);
};

const PRESETS: { label: string; from: number; to: number }[] = [
  { label: "Hôm nay", from: 0, to: 0 },
  { label: "7 ngày tới", from: 0, to: 6 },
  { label: "7 ngày qua", from: -6, to: 0 },
  { label: "30 ngày qua", from: -29, to: 0 },
];

type Criteria = { from: string; to: string; query: string; status: string; doctor: string };

function rangeErrorOf(c: Criteria): string | null {
  const days = Math.round((new Date(`${c.to}T00:00:00`).getTime() - new Date(`${c.from}T00:00:00`).getTime()) / 86_400_000) + 1;
  if (days < 1) return "Ngày kết thúc phải sau ngày bắt đầu.";
  if (days > MAX_DAYS) return `Chỉ tra cứu tối đa ${MAX_DAYS} ngày.`;
  return null;
}

// Tra cứu lịch hẹn mọi trạng thái (kể cả đã huỷ / vắng); chỉ xem, check-in làm ở màn Tiếp nhận.
// Điều kiện chỉ áp dụng khi bấm "Lọc" để lễ tân nhập xong rồi mới tải.
export function ReceptionLookupPage() {
  const today = toDateInput(new Date());
  const [draft, setDraft] = useState<Criteria>(() => ({ from: addDays(today, -6), to: addDays(today, 6), query: "", status: ALL, doctor: ALL }));
  const [applied, setApplied] = useState<Criteria | null>(null);
  const [page, setPage] = useState(1);
  const set = (patch: Partial<Criteria>) => setDraft((d) => ({ ...d, ...patch }));
  const draftError = rangeErrorOf(draft);

  const start = new Date(`${applied?.from ?? today}T00:00:00`).toISOString();
  const end = new Date(`${addDays(applied?.to ?? today, 1)}T00:00:00`).toISOString();
  const { data: list = [], isLoading, isError, refetch } = useReceptionAppointments(start, end, applied !== null);

  const { data: doctors = [] } = useDoctors();
  const q = applied?.query.trim().toLowerCase() ?? "";
  const shown = list.filter((a) => {
    if (applied?.status !== ALL && a.status !== applied?.status) return false;
    if (applied?.doctor !== ALL && a.doctorId !== applied?.doctor) return false;
    return !q || `${a.patient.fullName} ${a.patient.phone ?? ""} ${shortCode(a.id)}`.toLowerCase().includes(q);
  });
  // shortcut: phân trang phía client vì API trả đủ khoảng ngày (tối đa 100 ngày); dữ liệu lớn thì chuyển sang phân trang ở API
  const pageCount = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
  const current = Math.min(page, pageCount); // lịch có thể đổi khi tải lại mỗi 30 giây
  const pageRows = shown.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Tra cứu lịch hẹn</h1>
        <p className="text-xs text-muted-foreground">Chọn khoảng ngày và điều kiện rồi bấm Lọc để xem lịch hẹn.</p>
      </div>

      <form
        className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (draftError) return;
          setApplied(draft);
          setPage(1);
        }}
      >
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Từ ngày
            <Input type="date" value={draft.from} onChange={(e) => e.target.value && set({ from: e.target.value })} className="w-40" />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Đến ngày
            <Input type="date" value={draft.to} onChange={(e) => e.target.value && set({ to: e.target.value })} className="w-40" />
          </label>
          <div className="flex flex-wrap gap-2 pb-1">
            {PRESETS.map((p) => {
              const active = draft.from === addDays(today, p.from) && draft.to === addDays(today, p.to);
              return (
                <button
                  key={p.label}
                  type="button"
                  aria-pressed={active}
                  onClick={() => set({ from: addDays(today, p.from), to: addDays(today, p.to) })}
                  className={cn(
                    "rounded-full border px-3 py-1 text-xs font-medium transition-colors",
                    active ? "border-brand bg-brand-tint text-brand-tint-foreground" : "border-border text-muted-foreground hover:border-brand hover:text-brand"
                  )}
                >
                  {p.label}
                </button>
              );
            })}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-60 flex-1">
            <Search className="absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-outline" />
            <Input value={draft.query} onChange={(e) => set({ query: e.target.value })} placeholder="Mã hẹn, họ tên, số điện thoại" className="pl-8" aria-label="Tìm lịch hẹn" />
          </div>
          <Select value={draft.status} onValueChange={(status) => set({ status })}>
            <SelectTrigger className="w-44" aria-label="Lọc theo trạng thái">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>Mọi trạng thái</SelectItem>
              {(Object.keys(APPOINTMENT_STATUS) as AppointmentStatus[]).map((s) => (
                <SelectItem key={s} value={s}>
                  {APPOINTMENT_STATUS[s].label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={draft.doctor} onValueChange={(doctor) => set({ doctor })}>
            <SelectTrigger className="w-52" aria-label="Lọc theo bác sĩ">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>Tất cả bác sĩ</SelectItem>
              {doctors.map((d) => (
                <SelectItem key={d.id} value={d.id}>
                  {d.fullName}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button type="submit" disabled={!!draftError}>
            <Filter /> Lọc
          </Button>
        </div>
        {draftError && <p className="text-xs text-destructive">{draftError}</p>}
      </form>

      {applied === null ? (
        <EmptyState title="Chưa tra cứu" hint="Chọn điều kiện rồi bấm Lọc để hiển thị lịch hẹn." />
      ) : isLoading ? (
        <Skeleton className="h-48 rounded-2xl" />
      ) : isError ? (
        <EmptyState title="Không tải được lịch hẹn" action={<Button variant="outline" onClick={() => refetch()}>Thử lại</Button>} />
      ) : shown.length === 0 ? (
        <EmptyState title="Không có lịch hẹn" hint="Không có lịch hẹn khớp điều kiện tra cứu." />
      ) : (
        <div className="overflow-hidden rounded-2xl border border-border bg-card">
          {/* bảng cuộn riêng, tiêu đề cột dính trên cùng; thanh phân trang luôn ở đáy khung */}
          <div className="max-h-[calc(100dvh-22rem)] overflow-auto">
            <Table>
              <TableHeader className="sticky top-0 z-10 bg-card">
                <TableRow>
                  <TableHead>Mã hẹn</TableHead>
                  <TableHead>Ngày · ca</TableHead>
                  <TableHead>Bệnh nhân</TableHead>
                  <TableHead>Số điện thoại</TableHead>
                  <TableHead>Bác sĩ</TableHead>
                  <TableHead>Trạng thái</TableHead>
                  <TableHead>Ghi chú</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {pageRows.map((a) => (
                  <TableRow key={a.id}>
                    <TableCell className="align-middle font-mono text-xs text-muted-foreground">{shortCode(a.id)}</TableCell>
                    <TableCell className="align-middle text-xs whitespace-nowrap tabular-nums text-muted-foreground">
                      {new Date(a.scheduledAt).toLocaleDateString("vi-VN")} · {shiftRange(a.scheduledAt)}
                    </TableCell>
                    <TableCell>
                      <span className="font-medium text-foreground">{a.patient.fullName}</span>
                      <p className="text-[11px] text-muted-foreground">
                        {a.patient.gender === "female" ? "Nữ" : "Nam"} · {a.patient.dob}
                      </p>
                    </TableCell>
                    <TableCell className="align-middle text-xs whitespace-nowrap tabular-nums text-muted-foreground">{a.patient.phone ?? "—"}</TableCell>
                    <TableCell className="align-middle text-xs whitespace-nowrap text-muted-foreground">{a.doctorName ?? "Chưa có bác sĩ"}</TableCell>
                    <TableCell className="align-middle">
                      <StatusBadge status={a.status} />
                    </TableCell>
                    <TableCell className="max-w-56 align-middle text-[11px] whitespace-normal text-muted-foreground">{a.cancelReason ?? ""}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <Pager attached page={current} pageSize={PAGE_SIZE} total={shown.length} onPage={setPage} />
        </div>
      )}
    </div>
  );
}
