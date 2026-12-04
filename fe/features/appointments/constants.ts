import { formatDate } from "@/lib/utils";
import type { Appointment, AppointmentStatus } from "./types";

export const APPOINTMENT_STATUS: Record<AppointmentStatus, { label: string; hint: string; className: string }> = {
  requested: { label: "Chờ", hint: "Lịch cũ trước khi bỏ bước bác sĩ xác nhận.", className: "bg-warning/10 text-warning border-warning/40" },
  confirmed: { label: "Đã hẹn", hint: "Đã giữ suất trong ca, chờ check-in tại quầy lễ tân.", className: "bg-muted text-outline border-border" },
  checked_in: { label: "Đã đến", hint: "Lễ tân đã check-in, chờ bác sĩ gọi theo thứ tự check-in.", className: "bg-brand/10 text-brand border-brand/40" },
  in_progress: { label: "Đang khám", hint: "Bác sĩ đã bắt đầu khám.", className: "bg-coral/10 text-coral border-coral/40" },
  done: { label: "Xong", hint: "Đã có kết luận.", className: "bg-success/10 text-success border-success/40" },
  cancelled: { label: "Huỷ", hint: "Lịch đã bị huỷ.", className: "bg-muted text-muted-foreground border-border" },
  no_show: { label: "Vắng", hint: "Hết ca mà chưa check-in, hệ thống tự ghi vắng.", className: "bg-destructive/10 text-destructive border-destructive/40" },
};

export { formatDateTime } from "@/lib/utils";

/** Ca khám 2 giờ, khớp SHIFT_MINUTES của clinical; lịch hẹn giữ suất trong ca, không hẹn giờ chính xác. */
export const SHIFT_MINUTES = 120;
/** Giờ bắt đầu các ca, khớp SHIFT_STARTS của clinical */
export const SHIFT_STARTS = ["08:00", "10:00", "13:30", "15:30"];

/** Các ca của ngày `day` (YYYY-MM-DD, giờ máy) dưới dạng ISO giờ bắt đầu */
export function shiftsOf(day: string): string[] {
  return SHIFT_STARTS.map((t) => new Date(`${day}T${t}:00`).toISOString());
}

/** Ca đang diễn ra trong ngày; ngoài giờ thì lấy ca sắp tới, hết ngày thì ca cuối */
export function currentShift(day: string, now = new Date()): string {
  const shifts = shiftsOf(day);
  const running = shifts.find((s) => now >= new Date(s) && now.getTime() < new Date(s).getTime() + SHIFT_MINUTES * 60_000);
  return running ?? shifts.find((s) => new Date(s) > now) ?? shifts[shifts.length - 1];
}

/** Lịch thuộc ca: giờ hẹn nằm trong [đầu ca, đầu ca + 2 giờ), để lịch cũ đặt lệch giờ vẫn vào đúng ca */
export function inShift(scheduledAt: string, shiftStart: string): boolean {
  const t = new Date(scheduledAt).getTime();
  const s = new Date(shiftStart).getTime();
  return t >= s && t < s + SHIFT_MINUTES * 60_000;
}

const hhmm = (d: Date) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;

/** "08:00 – 10:00" của ca chứa giờ hẹn */
export function shiftRange(start: string): string {
  const d = new Date(shiftStartOf(start));
  return `${hhmm(d)} – ${hhmm(new Date(d.getTime() + SHIFT_MINUTES * 60_000))}`;
}

/** "Ca 08:00 – 10:00 · 03/12/2026" */
export function formatShift(start: string): string {
  return `Ca ${shiftRange(start)} · ${formatDate(new Date(start))}`;
}

export const formatClock = (iso: string) => hhmm(new Date(iso));

/** Giờ bắt đầu của ca chứa giờ hẹn; lịch cũ đặt lệch ca (ca 30 phút trước đây) vẫn quy về đúng ca */
function shiftStartOf(scheduledAt: string): string {
  const d = new Date(scheduledAt);
  const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return shiftsOf(day).find((s) => inShift(scheduledAt, s)) ?? d.toISOString();
}

/** Mã ngắn để đọc với bệnh nhân / lễ tân; id đầy đủ là UUID */
export const shortCode = (id: string) => `#${id.slice(0, 8).toUpperCase()}`;

/** Hàng chờ: cùng ca thì ai check-in trước đứng trước; lịch chưa check-in xếp sau theo giờ đặt. */
export function compareQueue(a: Appointment, b: Appointment): number {
  const shiftA = shiftStartOf(a.scheduledAt);
  const shiftB = shiftStartOf(b.scheduledAt);
  if (shiftA !== shiftB) return shiftA.localeCompare(shiftB);
  if (a.checkedInAt && b.checkedInAt) return a.checkedInAt.localeCompare(b.checkedInAt);
  if (a.checkedInAt || b.checkedInAt) return a.checkedInAt ? -1 : 1;
  return a.createdAt.localeCompare(b.createdAt);
}

/** Số thứ tự khám trong từng ca của từng bác sĩ, đánh theo giờ check-in (giữ nguyên khi đã vào khám / xong). */
export function queueNumbers(list: Appointment[]): Map<string, number> {
  const numbers = new Map<string, number>();
  const nextByShift = new Map<string, number>();
  const checkedIn = list.filter((a) => a.checkedInAt).sort((a, b) => a.checkedInAt!.localeCompare(b.checkedInAt!));
  for (const a of checkedIn) {
    const shift = `${a.doctorId}|${shiftStartOf(a.scheduledAt)}`;
    const n = (nextByShift.get(shift) ?? 0) + 1;
    nextByShift.set(shift, n);
    numbers.set(a.id, n);
  }
  return numbers;
}

export const PATIENT_CANCEL_REASONS = ["Bận việc đột xuất", "Muốn đổi sang ngày/giờ khác", "Tình trạng đã đỡ", "Đã khám ở nơi khác"];
export const DOCTOR_CANCEL_REASONS = ["Bác sĩ bận đột xuất", "Không thuộc chuyên môn, cần chuyển bác sĩ khác", "Bệnh nhân yêu cầu huỷ", "Lịch đặt trùng / nhầm"];
