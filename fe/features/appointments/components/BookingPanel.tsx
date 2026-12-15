"use client";

import { useEffect, useRef, useState } from "react";
import { vi } from "date-fns/locale";
import { CalendarDays, Check, ImagePlus, Loader2, Search, X } from "lucide-react";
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
import { cn, formatDate } from "@/lib/utils";
import { RELATIONSHIP_LABELS } from "@/features/patient-profile/constants";
import { useBookingDraft } from "@/features/suggestion/bookingDraft";
import type { PatientProfile } from "@/features/patient-profile/types";
import { useBookAppointment, useDoctors, useSlots } from "../hooks";
import type { Doctor, Slot } from "../types";

/** Số ngày được đặt trước, tính cả hôm nay */
const BOOKING_DAYS = 30;
const STRIP_DAYS = 7;
const WEEKDAY_SHORT = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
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
  { title: "Chọn ca khám", hint: "Ngày & khung giờ" },
  { title: "Chọn bác sĩ", hint: "Bác sĩ còn suất trong ca" },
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
                ? "border-brand bg-brand-tint"
                : "border-border bg-card hover:border-brand/60",
              i > reachable &&
                "cursor-not-allowed opacity-60 hover:border-border",
            )}
          >
            <span
              className={cn(
                "flex size-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold",
                i === current
                  ? "bg-brand text-brand-foreground"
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
          ? "border-brand bg-brand-tint"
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
                ? "border-brand bg-brand text-brand-foreground"
                : "border-border text-muted-foreground hover:border-brand/60",
            )}
          >
            <span className="capitalize">
              {i === 0
                ? "Hôm nay"
                : d.toLocaleDateString("vi-VN", { weekday: "long" })}
            </span>
            <span
              className={cn(
                "font-mono text-sm font-semibold",
                value !== key && "text-foreground",
              )}
            >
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
                ? "border-solid border-brand bg-brand text-brand-foreground"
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
  date,
  doctorCount,
  value,
  onChange,
}: {
  date: string;
  doctorCount: number;
  value: string;
  onChange: (slot: Slot) => void;
}) {
  const { data: slots = [], isLoading, isError, refetch } = useSlots(date);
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
  // ca đã bắt đầu hoặc mọi bác sĩ đều đủ suất thì ẩn, không đặt được nữa
  const open = slots.filter((s) => !s.past && s.fullDoctorIds.length < doctorCount);
  if (open.length === 0)
    return (
      <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-xs text-muted-foreground">
        Ngày này không còn ca trống, hãy chọn ngày khác.
      </p>
    );
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {open.map((s) => {
        const selected = value === s.start;
        return (
          <button
            key={s.start}
            type="button"
            onClick={() => onChange(s)}
            aria-pressed={selected}
            className={cn(
              "flex items-center justify-between gap-3 rounded-lg border px-4 py-3 text-left transition-colors",
              selected ? "border-brand bg-brand-tint" : "border-border hover:border-brand/60",
            )}
          >
            <span className="flex flex-col">
              <span className="text-[11px] text-muted-foreground">
                {s.label < "12:00" ? "Buổi sáng" : "Buổi chiều"}
              </span>
              <span className="font-mono text-sm font-semibold tabular-nums text-foreground">{s.label}</span>
            </span>
            {selected && <span className="text-[11px] font-medium text-brand">Đã chọn</span>}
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

function PhotoThumb({ file }: { file: File }) {
  const image = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const url = URL.createObjectURL(file);
    if (image.current) image.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file]);
  // ảnh chưa gửi chỉ nằm trong trình duyệt
  // eslint-disable-next-line @next/next/no-img-element
  return <img ref={image} alt={file.name} className="size-20 rounded-md border border-border object-cover" />;
}

export function BookingPanel({
  profiles,
  onCancel,
  onBooked,
}: {
  profiles: PatientProfile[];
  onCancel: () => void;
  onBooked: () => void;
}) {
  // bắt buộc chọn người khám ở bước cuối; tài khoản chỉ có một hồ sơ thì chọn sẵn
  const [profileId, setProfileId] = useState<string | null>(profiles.length === 1 ? profiles[0].id : null);
  const profile = profiles.find((p) => p.id === profileId) ?? null;
  const [query, setQuery] = useState("");
  const [doctor, setDoctor] = useState<Doctor | null>(null);
  const [date, setDate] = useState(() => ymd(startOfToday()));
  const [slot, setSlot] = useState<Slot | null>(null);
  const [step, setStep] = useState(0);
  const [symptoms, setSymptoms] = useState<string[]>([]);
  // điền sẵn những gì người bệnh đã nhập ở popup gợi ý bệnh
  const [description, setDescription] = useState(() => useBookingDraft.getState().description);
  const [onset, setOnset] = useState("");
  const [allergy, setAllergy] = useState("");
  const [photos, setPhotos] = useState<File[]>(() => useBookingDraft.getState().photos);
  const [photoError, setPhotoError] = useState("");
  const { data: doctors = [], isLoading } = useDoctors();
  const book = useBookAppointment();

  useEffect(() => useBookingDraft.getState().clearDraft(), []);

  const q = query.trim().toLowerCase();
  // chỉ bác sĩ còn suất trong ca đã chọn
  const shownDoctors = doctors.filter(
    (d) =>
      !slot?.fullDoctorIds.includes(d.id) &&
      (!q || `${d.fullName} ${d.description ?? ""}`.toLowerCase().includes(q)),
  );
  // các ô phụ ghép vào mô tả để bác sĩ và bước trích dữ kiện đều đọc được
  const reason = [
    description.trim(),
    symptoms.length > 0 && `Triệu chứng: ${symptoms.join(", ")}.`,
    onset && `Thời gian xuất hiện: ${onset}.`,
    allergy.trim() && `Tiền sử dị ứng / thuốc: ${allergy.trim()}.`,
  ]
    .filter(Boolean)
    .join("\n");
  const reachable = !slot ? 0 : !doctor ? 1 : 2;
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
          title="Chọn ngày & ca khám"
          action={
            <p className="text-[11px] text-muted-foreground">
              Mỗi ca 2 giờ; ca đã đủ người đặt sẽ không hiện
            </p>
          }
        >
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
            <p className="text-xs font-medium text-foreground">Chọn ca khám</p>
            <SlotGrid
              date={date}
              doctorCount={doctors.length}
              value={slot?.start ?? ""}
              onChange={(s) => {
                setSlot(s);
                if (doctor && s.fullDoctorIds.includes(doctor.id)) setDoctor(null);
                setStep(1);
              }}
            />
            <p className="rounded-lg bg-muted/60 px-3 py-2 text-[11px] text-muted-foreground">
              Đặt lịch giữ cho bạn một suất trong ca, không hẹn giờ chính xác. Hãy đến quầy lễ tân trong giờ của ca; thứ tự khám theo thời điểm check-in, không theo thời điểm đặt lịch.
            </p>
          </div>
          <div className="flex justify-between">
            <Button variant="ghost" onClick={onCancel}>
              Huỷ
            </Button>
            <Button variant="brand" disabled={!slot} onClick={() => setStep(1)}>
              Tiếp tục
            </Button>
          </div>
        </Section>
      )}

      {step === 1 && slot && (
        <Section
          step={2}
          title="Chọn bác sĩ còn suất trong ca"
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
          <Picked
            items={[
              {
                label: "Ca khám",
                value: (
                  <>
                    {slot.label} · <span className="capitalize">{formatDay(date)}</span>
                  </>
                ),
              },
            ]}
          />
          {isLoading && (
            <p className="text-xs text-muted-foreground">
              Đang tải danh sách bác sĩ…
            </p>
          )}
          {!isLoading && shownDoctors.length === 0 && (
            <p className="text-xs text-muted-foreground">
              Không có bác sĩ còn suất phù hợp trong ca này.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            {shownDoctors.map((d) => (
              <DoctorCard
                key={d.id}
                doctor={d}
                selected={doctor?.id === d.id}
                onSelect={() => {
                  setDoctor(d);
                  setStep(2);
                }}
              />
            ))}
          </div>
          <div className="flex justify-between">
            <Button variant="ghost" onClick={() => setStep(0)}>
              ← Quay lại
            </Button>
            <Button
              variant="brand"
              disabled={!doctor}
              onClick={() => setStep(2)}
            >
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
              {
                label: "Ca khám",
                value: (
                  <>
                    {slot.label} ·{" "}
                    <span className="capitalize">{formatDay(date)}</span>
                  </>
                ),
              },
              { label: "Bác sĩ", value: doctor.fullName },
            ]}
          />
          <Field label="Hồ sơ người khám *" hint={profile ? `${profile.gender === "female" ? "Nữ" : "Nam"} · ${formatDate(profile.dob)} · ${profile.phone ?? "Chưa có số điện thoại"}` : "Chọn hồ sơ của người sẽ đến khám trước khi mô tả tình trạng."}>
            <Select value={profileId ?? ""} onValueChange={setProfileId}>
              <SelectTrigger className="w-full sm:w-96" aria-label="Hồ sơ người khám">
                <SelectValue placeholder="Chọn hồ sơ" />
              </SelectTrigger>
              <SelectContent>
                {profiles.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.full_name} · {RELATIONSHIP_LABELS[p.relationship]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          {/* chưa chọn hồ sơ thì khoá mọi ô mô tả: mô tả gắn với đúng người khám */}
          <fieldset disabled={!profile} className="flex flex-col gap-5 disabled:opacity-50">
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
          <Field label={`Ảnh vùng da (không bắt buộc, ${photos.length}/3)`} hint="Ảnh rõ, đủ sáng giúp bác sĩ xem trước. JPEG, PNG hoặc WebP, tối đa 10 MB mỗi ảnh. Chỉ bác sĩ khám cho bạn xem được.">
            <div className="flex flex-wrap items-start gap-2">
              {photos.map((photo, index) => (
                <div key={`${photo.name}-${index}`} className="relative">
                  <PhotoThumb file={photo} />
                  <button type="button" aria-label={`Bỏ ảnh ${photo.name}`} className="absolute right-1 top-1 rounded-full bg-background/90 p-0.5" onClick={() => setPhotos(photos.filter((_, i) => i !== index))}><X className="size-3.5" /></button>
                </div>
              ))}
              {photos.length < 3 && (
                <label className="flex size-20 cursor-pointer flex-col items-center justify-center gap-1 rounded-md border border-dashed border-border text-[11px] text-muted-foreground hover:border-brand/60">
                  <ImagePlus className="size-4" />Thêm ảnh
                  <input className="sr-only" type="file" accept="image/jpeg,image/png,image/webp" multiple aria-label="Thêm ảnh vùng da" onChange={(e) => {
                    const added = Array.from(e.target.files ?? []);
                    e.target.value = "";
                    if (photos.length + added.length > 3 || added.some((f) => !["image/jpeg", "image/png", "image/webp"].includes(f.type) || f.size > 10 * 1024 * 1024)) {
                      setPhotoError("Tối đa 3 ảnh JPEG, PNG hoặc WebP, mỗi ảnh không quá 10 MB."); return;
                    }
                    setPhotoError(""); setPhotos([...photos, ...added]);
                  }} />
                </label>
              )}
            </div>
            {photoError && <p role="alert" className="text-xs text-destructive">{photoError}</p>}
          </Field>
          </fieldset>
          <div className="flex justify-between">
            <Button variant="ghost" onClick={() => setStep(1)}>
              ← Quay lại
            </Button>
            <Button
              variant="brand"
              disabled={!description.trim() || !profile || book.isPending}
              onClick={() =>
                profile &&
                book.mutate(
                  {
                    profileId: profile.id,
                    doctorId: doctor.id,
                    scheduledAt: slot.start,
                    reason,
                    photos,
                  },
                  {
                    onSuccess: onBooked,
                    onError: () => {
                      setDoctor(null);
                      setStep(1); // bác sĩ vừa đủ suất trong ca: quay lại chọn bác sĩ khác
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
