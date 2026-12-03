"use client";

import { useState } from "react";
import { vi } from "date-fns/locale";
import { CalendarDays, Check, Loader2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { Input } from "@/components/ui/input";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import type { PatientProfile } from "@/features/patient-profile/types";
import { useBookAppointment, useDoctorSlots, useDoctors } from "../hooks";
import type { Doctor } from "../types";

/** Số ngày được đặt trước, tính cả hôm nay */
const BOOKING_DAYS = 30;
const STRIP_DAYS = 7;
const WEEKDAY_SHORT = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
const SESSIONS = [
  { id: "morning", label: "Ca sáng (08:00 – 11:30)" },
  { id: "afternoon", label: "Ca chiều (13:30 – 17:00)" },
] as const;
type Session = (typeof SESSIONS)[number]["id"];
const QUICK_SYMPTOMS = [
  "Mụn viêm / mụn ẩn",
  "Ngứa / phát ban",
  "Khô bong tróc da",
  "Nám / sạm da",
  "Rụng tóc nhiều",
];
const ONSETS = [
  "Dưới 3 ngày",
  "Khoảng 1 tuần",
  "Vài tuần",
  "Hơn 1 tháng",
  "Nhiều năm / tái đi tái lại",
];
const MAX_REASON = 1000; // giới hạn backend; mô tả chừa 300 ký tự cho các ô phụ ghép vào

const pad = (n: number) => String(n).padStart(2, "0");
const ymd = (d: Date) =>
  `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const fromYmd = (s: string) => new Date(`${s}T00:00:00`);

function addDays(base: Date, n: number): Date {
  const d = new Date(base);
  d.setDate(d.getDate() + n);
  return d;
}

function startOfToday(): Date {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  return d;
}

function formatDay(s: string): string {
  return fromYmd(s).toLocaleDateString("vi-VN", {
    weekday: "long",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

const STEPS = [
  { title: "Chọn bác sĩ", hint: "Bác sĩ phụ trách khám" },
  { title: "Chọn ca khám", hint: "Ngày & khung giờ" },
  { title: "Mô tả ban đầu", hint: "Tình trạng da hiện tại" },
];

// Bấm được vào bước đã qua để quay lại sửa; bước phía sau chỉ mở khi đã chọn đủ
function Stepper({
  current,
  reachable,
  onGo,
}: {
  current: number;
  reachable: number;
  onGo: (step: number) => void;
}) {
  return (
    <ol className="grid grid-cols-3 gap-2">
      {STEPS.map((s, i) => (
        <li key={s.title}>
          <button
            type="button"
            disabled={i > reachable}
            onClick={() => onGo(i)}
            aria-current={i === current ? "step" : undefined}
            className={cn(
              "flex w-full items-center gap-2 rounded-xl border px-3 py-2 text-left transition-colors",
              i === current
                ? "border-brand bg-brand/5"
                : "border-border bg-card hover:border-brand/60",
              i > reachable &&
                "cursor-not-allowed opacity-60 hover:border-border",
            )}
          >
            <span
              className={cn(
                "flex size-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold",
                i === current
                  ? "bg-brand text-white"
                  : i < current
                    ? "bg-brand/15 text-brand"
                    : "bg-muted text-muted-foreground",
              )}
            >
              {i < current ? <Check className="size-3.5" /> : i + 1}
            </span>
            <span className="min-w-0">
              <span className="block truncate text-xs font-medium text-foreground">
                {s.title}
              </span>
              <span className="block truncate text-[11px] text-muted-foreground">
                {s.hint}
              </span>
            </span>
          </button>
        </li>
      ))}
    </ol>
  );
}

// Thông tin đã chọn ở các bước trước; muốn đổi thì bấm lại bước trên thanh bước
function Picked({
  items,
}: {
  items: { label: string; value: React.ReactNode }[];
}) {
  return (
    <div className="grid gap-2 rounded-xl border border-border bg-muted/40 p-3 sm:grid-cols-2">
      {items.map((it) => (
        <div key={it.label} className="min-w-0">
          <p className="text-[11px] text-muted-foreground">{it.label}</p>
          <p className="truncate text-sm font-medium text-foreground">
            {it.value}
          </p>
        </div>
      ))}
    </div>
  );
}

function Section({
  step,
  title,
  desc,
  action,
  children,
}: {
  step: number;
  title: string;
  desc?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="space-y-4 rounded-2xl border border-border bg-card p-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-1">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-brand">
            Bước {step} / {STEPS.length}
          </p>
          <h2 className="font-serif text-lg font-semibold text-foreground">
            {title}
          </h2>
          {desc && <p className="text-xs text-muted-foreground">{desc}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

function DoctorCard({
  doctor,
  selected,
  onSelect,
}: {
  doctor: Doctor;
  selected: boolean;
  onSelect: () => void;
}) {
  const initials = doctor.fullName
    .split(" ")
    .slice(-2)
    .map((w) => w[0])
    .join("");
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={cn(
        "flex flex-col gap-3 rounded-xl border p-4 text-left transition-colors",
        selected
          ? "border-brand bg-brand/5"
          : "border-border hover:border-brand/60",
      )}
    >
      <div className="flex items-center gap-3">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-brand/10 text-sm font-semibold text-brand">
          {initials}
        </span>
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold text-foreground">
            {doctor.fullName}
          </span>
          <span className="block text-[11px] text-muted-foreground">
            Da liễu
          </span>
        </span>
      </div>
      <p className="line-clamp-2 min-h-8 text-xs text-muted-foreground">
        {doctor.description || "Bác sĩ chuyên khoa Da liễu."}
      </p>
      <span
        className={cn(
          "ml-auto inline-flex items-center gap-1 text-xs font-medium",
          selected ? "text-brand" : "text-foreground",
        )}
      >
        {selected ? (
          <>
            Đã chọn <Check className="size-3.5" />
          </>
        ) : (
          "Chọn bác sĩ →"
        )}
      </span>
    </button>
  );
}

// Dải 7 ngày từ hôm nay; ngày xa hơn chọn qua lịch tháng
function DayStrip({
  value,
  onChange,
}: {
  value: string;
  onChange: (date: string) => void;
}) {
  const today = startOfToday();
  const last = addDays(today, BOOKING_DAYS - 1);
  const days = Array.from({ length: STRIP_DAYS }, (_, i) => addDays(today, i));
  const inStrip = days.some((d) => ymd(d) === value);
  return (
    <div className="flex flex-wrap gap-2">
      {days.map((d, i) => {
        const key = ymd(d);
        return (
          <button
            key={key}
            type="button"
            onClick={() => onChange(key)}
            aria-pressed={value === key}
            className={cn(
              "flex min-w-20 flex-col rounded-lg border px-3 py-2 text-left text-xs transition-colors",
              value === key
                ? "border-brand bg-brand/5 text-foreground"
                : "border-border text-muted-foreground hover:border-brand/60",
            )}
          >
            <span className="capitalize">
              {i === 0
                ? "Hôm nay"
                : d.toLocaleDateString("vi-VN", { weekday: "long" })}
            </span>
            <span className="font-mono text-sm font-semibold text-foreground">
              {pad(d.getDate())}/{pad(d.getMonth() + 1)}
            </span>
          </button>
        );
      })}
      <Popover>
        <PopoverTrigger asChild>
          <button
            type="button"
            className={cn(
              "flex min-w-20 flex-col items-start justify-center rounded-lg border border-dashed px-3 py-2 text-xs transition-colors",
              value && !inStrip
                ? "border-brand bg-brand/5 text-foreground"
                : "border-border text-muted-foreground hover:border-brand/60",
            )}
          >
            <CalendarDays className="size-4" />
            <span>
              {value && !inStrip
                ? fromYmd(value).toLocaleDateString("vi-VN", {
                    day: "2-digit",
                    month: "2-digit",
                  })
                : "Ngày khác"}
            </span>
          </button>
        </PopoverTrigger>
        <PopoverContent className="w-auto p-0" align="start">
          <Calendar
            mode="single"
            locale={vi}
            weekStartsOn={1}
            selected={value ? fromYmd(value) : undefined}
            onSelect={(d) => d && onChange(ymd(d))}
            disabled={[{ before: today }, { after: last }]}
            startMonth={today}
            endMonth={last}
            showOutsideDays={false}
            formatters={{ formatWeekdayName: (d) => WEEKDAY_SHORT[d.getDay()] }}
            // hôm nay chỉ tô chữ, để không lẫn với ngày đang chọn
            classNames={{ today: "font-semibold text-brand" }}
          />
        </PopoverContent>
      </Popover>
    </div>
  );
}

function SlotGrid({
  doctorId,
  date,
  session,
  value,
  onChange,
}: {
  doctorId: string;
  date: string;
  session: Session;
  value: string;
  onChange: (start: string, label: string) => void;
}) {
  const {
    data: slots = [],
    isLoading,
    isError,
    refetch,
  } = useDoctorSlots(doctorId, date);
  if (isLoading)
    return <p className="text-xs text-muted-foreground">Đang tải ca khám…</p>;
  if (isError)
    return (
      <p className="text-xs text-destructive">
        Không tải được ca khám.{" "}
        <button type="button" onClick={() => refetch()} className="underline">
          Thử lại
        </button>
      </p>
    );
  const shown = slots.filter((s) =>
    session === "morning" ? s.label < "12:00" : s.label >= "12:00",
  );
  return (
    <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
      {shown.map((s) => {
        const disabled = s.taken || s.past;
        const selected = value === s.start;
        return (
          <button
            key={s.start}
            type="button"
            disabled={disabled}
            onClick={() => onChange(s.start, s.label)}
            aria-pressed={selected}
            className={cn(
              "flex flex-col items-center rounded-lg border py-2.5 text-xs transition-colors",
              selected
                ? "border-brand bg-brand/5"
                : "border-border hover:border-brand/60",
              disabled &&
                "cursor-not-allowed border-dashed bg-muted text-muted-foreground hover:border-border",
            )}
          >
            <span
              className={cn(
                "font-mono text-sm font-semibold",
                disabled ? "line-through" : "text-foreground",
              )}
            >
              {s.label}
            </span>
            <span
              className={cn(
                "text-[11px]",
                selected ? "font-medium text-brand" : "text-muted-foreground",
              )}
            >
              {selected
                ? "Đã chọn"
                : s.taken
                  ? "Đã đặt"
                  : s.past
                    ? "Đã qua"
                    : "Còn trống"}
            </span>
          </button>
        );
      })}
    </div>
  );
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <p className="text-xs font-medium text-foreground">{label}</p>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function BookingPanel({
  profile,
  onCancel,
  onBooked,
}: {
  profile: PatientProfile;
  onCancel: () => void;
  onBooked: () => void;
}) {
  const [query, setQuery] = useState("");
  const [doctor, setDoctor] = useState<Doctor | null>(null);
  const [date, setDate] = useState(() => ymd(startOfToday()));
  const [session, setSession] = useState<Session>("morning");
  const [slot, setSlot] = useState<{ start: string; label: string } | null>(
    null,
  );
  const [step, setStep] = useState(0);
  const [symptoms, setSymptoms] = useState<string[]>([]);
  const [description, setDescription] = useState("");
  const [onset, setOnset] = useState("");
  const [allergy, setAllergy] = useState("");
  const { data: doctors = [], isLoading } = useDoctors();
  const book = useBookAppointment();

  const q = query.trim().toLowerCase();
  const shownDoctors = q
    ? doctors.filter((d) =>
        `${d.fullName} ${d.description ?? ""}`.toLowerCase().includes(q),
      )
    : doctors;
  // các ô phụ ghép vào mô tả để bác sĩ và bước trích dữ kiện đều đọc được
  const reason = [
    description.trim(),
    symptoms.length > 0 && `Triệu chứng: ${symptoms.join(", ")}.`,
    onset && `Thời gian xuất hiện: ${onset}.`,
    allergy.trim() && `Tiền sử dị ứng / thuốc: ${allergy.trim()}.`,
  ]
    .filter(Boolean)
    .join("\n");
  const reachable = !doctor ? 0 : !slot ? 1 : 2;
  return (
    <div className="flex flex-col gap-5 pb-2">
      <div className="space-y-1">
        <h1 className="font-serif text-2xl font-semibold tracking-tight text-foreground">
          Đặt lịch khám da liễu
        </h1>
        <p className="text-sm text-muted-foreground">
          Hoàn tất 3 bước dưới đây để giữ ca khám và giúp bác sĩ nắm trước tình
          trạng da của bạn.
        </p>
      </div>
      <Stepper current={step} reachable={reachable} onGo={setStep} />

      {step === 0 && (
        <Section
          step={1}
          title="Chọn bác sĩ phù hợp"
          action={
            <div className="relative w-full sm:w-64">
              <Search className="absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Tìm bác sĩ…"
                className="pl-8"
                aria-label="Tìm bác sĩ"
              />
            </div>
          }
        >
          {isLoading && (
            <p className="text-xs text-muted-foreground">
              Đang tải danh sách bác sĩ…
            </p>
          )}
          {!isLoading && shownDoctors.length === 0 && (
            <p className="text-xs text-muted-foreground">
              Không tìm thấy bác sĩ phù hợp.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            {shownDoctors.map((d) => (
              <DoctorCard
                key={d.id}
                doctor={d}
                selected={doctor?.id === d.id}
                onSelect={() => {
                  if (doctor?.id !== d.id) setSlot(null);
                  setDoctor(d);
                  setStep(1);
                }}
              />
            ))}
          </div>
          <div className="flex justify-between">
            <Button variant="ghost" onClick={onCancel}>
              Huỷ
            </Button>
            <Button
              variant="brand"
              disabled={!doctor}
              onClick={() => setStep(1)}
            >
              Tiếp tục
            </Button>
          </div>
        </Section>
      )}

      {step === 1 && doctor && (
        <Section
          step={2}
          title="Chọn ngày & ca khám"
          action={
            <p className="text-[11px] text-muted-foreground">
              Mỗi lượt khám kéo dài 30 phút
            </p>
          }
        >
          <Picked items={[{ label: "Bác sĩ", value: doctor.fullName }]} />
          <Field label="Chọn ngày khám">
            <DayStrip
              value={date}
              onChange={(d) => {
                setDate(d);
                setSlot(null);
              }}
            />
          </Field>
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium text-foreground">
                Chọn ca & khung giờ
              </p>
              <div
                className="flex rounded-lg border border-border p-0.5"
                role="radiogroup"
                aria-label="Buổi khám"
              >
                {SESSIONS.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    role="radio"
                    aria-checked={session === s.id}
                    onClick={() => setSession(s.id)}
                    className={cn(
                      "rounded-md px-3 py-1 text-xs transition-colors",
                      session === s.id
                        ? "bg-brand/10 font-medium text-brand"
                        : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>
            <SlotGrid
              doctorId={doctor.id}
              date={date}
              session={session}
              value={slot?.start ?? ""}
              onChange={(start, label) => setSlot({ start, label })}
            />
          </div>
          <div className="flex justify-between">
            <Button variant="ghost" onClick={() => setStep(0)}>
              ← Quay lại
            </Button>
            <Button variant="brand" disabled={!slot} onClick={() => setStep(2)}>
              Tiếp tục
            </Button>
          </div>
        </Section>
      )}

      {step === 2 && doctor && slot && (
        <Section
          step={3}
          title="Mô tả ban đầu trước khi khám"
          desc="Giúp bác sĩ nắm trước tình trạng để chuẩn bị và rút ngắn thời gian khám."
        >
          <Picked
            items={[
              { label: "Bác sĩ", value: doctor.fullName },
              {
                label: "Ca khám",
                value: (
                  <>
                    {slot.label} ·{" "}
                    <span className="capitalize">{formatDay(date)}</span>
                  </>
                ),
              },
            ]}
          />
          <Field label="Chọn nhanh triệu chứng thường gặp (không bắt buộc)">
            <div className="flex flex-wrap gap-2">
              {QUICK_SYMPTOMS.map((s) => {
                const on = symptoms.includes(s);
                return (
                  <button
                    key={s}
                    type="button"
                    aria-pressed={on}
                    onClick={() =>
                      setSymptoms(
                        on ? symptoms.filter((x) => x !== s) : [...symptoms, s],
                      )
                    }
                    className={cn(
                      "rounded-full border px-3 py-1 text-xs transition-colors",
                      on
                        ? "border-brand bg-brand/10 text-brand"
                        : "border-border text-muted-foreground hover:border-brand/60",
                    )}
                  >
                    {on ? "✓ " : "+ "}
                    {s}
                  </button>
                );
              })}
            </div>
          </Field>
          <Field
            label="Mô tả tình trạng da & lý do khám *"
            hint="Vùng da bị, xuất hiện từ khi nào, ngứa/đau, đã dùng thuốc gì…"
          >
            <Textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Ví dụ: Da mặt nổi nhiều mụn viêm vùng má khoảng 2 tuần nay, hơi ngứa…"
              maxLength={MAX_REASON - 300}
              rows={4}
              aria-label="Mô tả tình trạng da"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Thời gian xuất hiện tình trạng">
              <Select value={onset} onValueChange={setOnset}>
                <SelectTrigger
                  className="w-full"
                  aria-label="Thời gian xuất hiện"
                >
                  <SelectValue placeholder="Chọn khoảng thời gian" />
                </SelectTrigger>
                <SelectContent>
                  {ONSETS.map((o) => (
                    <SelectItem key={o} value={o}>
                      {o}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Tiền sử dị ứng / thuốc đang dùng">
              <Input
                value={allergy}
                onChange={(e) => setAllergy(e.target.value)}
                maxLength={150}
                placeholder="Ví dụ: dị ứng penicillin, đang bôi kem dưỡng ẩm"
              />
            </Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Người khám"
              hint="Đổi hồ sơ ở thanh bên nếu đặt cho người khác."
            >
              <Input value={profile.full_name} readOnly disabled />
            </Field>
            <Field label="Số điện thoại">
              <Input
                value={profile.phone ?? "Chưa có trong hồ sơ"}
                readOnly
                disabled
              />
            </Field>
          </div>
          <div className="flex justify-between">
            <Button variant="ghost" onClick={() => setStep(1)}>
              ← Quay lại
            </Button>
            <Button
              variant="brand"
              disabled={!description.trim() || book.isPending}
              onClick={() =>
                book.mutate(
                  {
                    profileId: profile.id,
                    doctorId: doctor.id,
                    scheduledAt: slot.start,
                    reason,
                  },
                  {
                    onSuccess: onBooked,
                    onError: () => {
                      setSlot(null);
                      setStep(1); // ca vừa bị người khác đặt: quay lại chọn ca khác
                    },
                  },
                )
              }
            >
              {book.isPending && <Loader2 className="size-4 animate-spin" />}
              Xác nhận đặt lịch
            </Button>
          </div>
        </Section>
      )}
    </div>
  );
}
