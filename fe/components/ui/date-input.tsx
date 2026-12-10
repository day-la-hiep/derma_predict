"use client";

import * as React from "react";
import { vi } from "date-fns/locale";
import { CalendarDays } from "lucide-react";

import { Calendar } from "@/components/ui/calendar";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

// input type="date" hiển thị theo locale trình duyệt (thường mm/dd/yyyy); ô này luôn hiện dd/mm/yyyy,
// còn giá trị trao đổi vẫn là yyyy-mm-dd như input gốc để không phải đổi API
const pad = (n: number) => String(n).padStart(2, "0");
const toIsoDate = (date: Date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
const fromIsoDate = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const toDisplay = (iso: string) => (/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso.split("-").reverse().join("/") : "");

function parseDisplay(text: string): string | null {
  const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(text);
  if (!match) return null;
  const [, d, m, y] = match;
  const date = new Date(Number(y), Number(m) - 1, Number(d));
  // loại ngày không tồn tại như 31/02
  if (date.getMonth() !== Number(m) - 1 || date.getDate() !== Number(d)) return null;
  return `${y}-${m}-${d}`;
}

// tự chèn dấu / khi gõ số liền
function maskDigits(text: string): string {
  const digits = text.replace(/\D/g, "").slice(0, 8);
  return [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4, 8)].filter(Boolean).join("/");
}

type DateInputProps = Omit<React.ComponentProps<"input">, "value" | "onChange" | "type" | "min" | "max"> & {
  value: string;
  onChange: (value: string) => void;
  min?: string;
  max?: string;
  inputClassName?: string;
};

function DateInput({ value, onChange, min, max, className, inputClassName, disabled, ...props }: DateInputProps) {
  const [text, setText] = React.useState(toDisplay(value));
  const [shown, setShown] = React.useState(value);
  const [open, setOpen] = React.useState(false);
  // giá trị đổi từ ngoài (nút ngày trước/sau, nạp dữ liệu) thì hiện lại theo giá trị mới
  if (value !== shown) {
    setShown(value);
    setText(toDisplay(value));
  }

  const inRange = (iso: string) => (!min || iso >= min) && (!max || iso <= max);
  const handleText = (raw: string) => {
    const next = maskDigits(raw);
    setText(next);
    if (!next) {
      setShown("");
      onChange("");
      return;
    }
    const iso = parseDisplay(next);
    if (iso && inRange(iso)) {
      setShown(iso);
      onChange(iso);
    }
  };

  const selected = value ? fromIsoDate(value) : undefined;
  const thisYear = new Date().getFullYear();
  return (
    <div className={cn("relative", className)}>
      <Input
        {...props}
        type="text"
        inputMode="numeric"
        placeholder="dd/mm/yyyy"
        pattern="\d{2}/\d{2}/\d{4}"
        title="Nhập ngày theo dạng dd/mm/yyyy"
        value={text}
        disabled={disabled}
        onChange={(event) => handleText(event.target.value)}
        className={cn("tabular-nums", inputClassName, "pr-10")}
      />
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button
            type="button"
            disabled={disabled}
            aria-label="Chọn ngày trên lịch"
            className="absolute right-1.5 top-1/2 flex size-8 -translate-y-1/2 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50"
          >
            <CalendarDays className="size-4" />
          </button>
        </PopoverTrigger>
        <PopoverContent className="w-auto p-0" align="end">
          <Calendar
            mode="single"
            locale={vi}
            captionLayout="dropdown"
            selected={selected}
            defaultMonth={selected}
            startMonth={min ? fromIsoDate(min) : new Date(thisYear - 110, 0)}
            endMonth={max ? fromIsoDate(max) : new Date(thisYear + 5, 11)}
            disabled={[...(min ? [{ before: fromIsoDate(min) }] : []), ...(max ? [{ after: fromIsoDate(max) }] : [])]}
            onSelect={(date) => {
              if (!date) return;
              const iso = toIsoDate(date);
              setShown(iso);
              setText(toDisplay(iso));
              onChange(iso);
              setOpen(false);
            }}
          />
        </PopoverContent>
      </Popover>
    </div>
  );
}

export { DateInput };
