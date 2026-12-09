"use client";

import { useId, useRef, useState } from "react";
import { ChevronDown, Plus, Sparkles, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { HintIcon } from "@/components/ui/hint";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import type { Tri } from "../types";
import type { VocabOption } from "../vocabulary";

export function Field({ label, hint, count, className, children }: { label: string; hint?: string; count?: number; className?: string; children: React.ReactNode }) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div className="flex items-center gap-1 text-xs font-medium text-muted-foreground">
        {label}
        {hint && <HintIcon content={hint} />}
        {!!count && <span className="ml-auto font-normal tabular-nums">{count} đã chọn</span>}
      </div>
      {children}
    </div>
  );
}

const chip = (on: boolean) =>
  cn(
    "rounded-full border px-3 py-1 text-xs font-medium transition-colors",
    on ? "border-brand bg-brand-tint text-brand-tint-foreground" : "border-border text-muted-foreground hover:border-brand hover:text-brand"
  );

// lựa chọn giao diện là chuỗi; thuật ngữ y khoa là value của Controlled Vocabulary (lưu ID, hiện tên Việt)
export type Option = string | VocabOption;
const toOption = (o: Option): VocabOption => (typeof o === "string" ? { value: o, label: o } : o);

function EmptyVocab() {
  return <p className="text-xs text-muted-foreground">Chưa có value đã duyệt trong bộ chuẩn.</p>;
}

export function ChipMulti({ options, value, onChange }: { options: readonly Option[]; value: string[]; onChange: (v: string[]) => void }) {
  const toggle = (o: string) => onChange(value.includes(o) ? value.filter((x) => x !== o) : [...value, o]);
  if (!options.length) return <EmptyVocab />;
  return (
    <div className="flex flex-wrap gap-1.5">
      {options.map(toOption).map((o) => (
        <button key={o.value} type="button" title={o.hint} aria-pressed={value.includes(o.value)} onClick={() => toggle(o.value)} className={chip(value.includes(o.value))}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

// bấm lại lựa chọn đang chọn để bỏ chọn, vì nhiều trường được phép để trống
export function ChipSingle({ options, value, onChange }: { options: readonly Option[]; value: string; onChange: (v: string) => void }) {
  if (!options.length) return <EmptyVocab />;
  return (
    <div className="flex flex-wrap gap-1.5" role="radiogroup">
      {options.map(toOption).map((o) => (
        <button key={o.value} type="button" role="radio" title={o.hint} aria-checked={value === o.value} onClick={() => onChange(value === o.value ? "" : o.value)} className={chip(value === o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

function normalizeSearch(text: string) {
  return text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
}

// Chữ đang tìm chỉ lọc danh mục; chỉ chọn một kết quả mới ghi ID vào dữ kiện.
// Có `chips` thì chip đã chọn và ô tìm nằm chung một khung (chọn nhiều).
export function VocabPicker({ options, value, onChange, placeholder, className, chips, ...rest }: {
  options: readonly VocabOption[];
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  className?: string;
  chips?: React.ReactNode;
  "aria-label"?: string;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const listId = useId();
  const selected = options.find((option) => option.value === value);
  const words = normalizeSearch(query).trim().split(/\s+/).filter(Boolean);
  const filtered = options.filter((option) => words.every((word) =>
    normalizeSearch(`${option.label} ${option.search ?? ""} ${option.value}`).includes(word)
  ));
  const choose = (id: string) => { onChange(id); input.current?.focus(); setOpen(false); setQuery(""); };
  return <div className={cn("relative min-w-0", className)} onBlur={(event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) { setOpen(false); setQuery(""); }
  }}>
    <div className={cn("flex flex-col", chips && "cursor-text gap-1.5 rounded-xl border border-input px-2.5 py-2 focus-within:border-brand")}
      onClick={() => chips && input.current?.focus()}>
    {chips}
    <div className="flex items-center gap-1">
      <Input ref={input} role="combobox" aria-label={rest["aria-label"] ?? placeholder} aria-autocomplete="list" aria-expanded={open}
        aria-controls={listId} autoComplete="off" placeholder={placeholder}
        className={cn("min-w-0", chips ? "h-7 border-0 bg-transparent px-1 shadow-none focus-visible:ring-0 dark:bg-transparent" : "h-9")}
        value={open ? query : selected?.label ?? value} title={selected?.hint}
        onFocus={() => { setOpen(true); setQuery(""); }}
        onClick={() => setOpen(true)}
        onChange={(event) => { setQuery(event.target.value); setOpen(true); }}
        onKeyDown={(event) => {
          if (event.key === "Escape") { setOpen(false); setQuery(""); }
          if (event.key === "ArrowDown") { event.preventDefault(); setOpen(true); list.current?.querySelector<HTMLButtonElement>("button")?.focus(); }
          if (event.key === "Enter") { event.preventDefault(); if (open && filtered.length === 1) choose(filtered[0].value); }
        }} />
      {value && <Button type="button" variant="ghost" size="icon-xs" aria-label={`Bỏ ${selected?.label ?? value}`} onClick={() => { onChange(""); setQuery(""); }}><X /></Button>}
      {chips && <Button type="button" variant="ghost" size="icon-xs" tabIndex={-1} aria-label={open ? "Đóng danh sách" : "Mở danh sách"}
        onClick={(event) => { event.stopPropagation(); if (open) setOpen(false); else input.current?.focus(); }}>
        <ChevronDown className={cn("transition-transform", open && "rotate-180")} />
      </Button>}
    </div>
    </div>
    {open && <div ref={list} id={listId} role="listbox" aria-label={placeholder}
      className="absolute top-full z-30 mt-1 max-h-60 w-full overflow-auto rounded-md border border-border bg-popover p-1 shadow-sm"
      onKeyDown={(event) => {
        const buttons = Array.from(list.current?.querySelectorAll<HTMLButtonElement>("button") ?? []);
        const index = buttons.indexOf(event.target as HTMLButtonElement);
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault(); buttons[(index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length]?.focus();
        }
        if (event.key === "Escape") { event.preventDefault(); input.current?.focus(); setOpen(false); }
      }}>
      {filtered.length ? filtered.map((option) => <button key={option.value} type="button" role="option" aria-selected={option.value === value}
        tabIndex={-1} title={option.hint} className="block w-full rounded-sm px-2 py-2 text-left text-sm hover:bg-accent focus:bg-accent focus:outline-none"
        onClick={() => choose(option.value)}><span className="flex items-center justify-between gap-3"><span>{option.label}</span>{option.badge && <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-brand-tint px-2 py-0.5 text-[10px] font-medium text-brand-tint-foreground"><Sparkles className="size-3" aria-hidden="true" />{option.badge}</span>}</span></button>)
        : <p className="px-2 py-3 text-xs text-muted-foreground">{options.length ? "Không tìm thấy thuật ngữ." : "Không còn lựa chọn."}</p>}
    </div>}
  </div>;
}

export function VocabTags({ options, value, onChange, placeholder, label }: {
  options: readonly VocabOption[];
  value: string[];
  onChange: (v: string[]) => void;
  placeholder: string;
  label: (id: string) => string;
}) {
  const chips = value.length > 0 && (
    <div className="flex flex-wrap gap-1.5">
      {value.map((id) => (
        <span key={id} className="inline-flex items-center gap-1.5 rounded-md bg-brand-tint px-2 py-0.5 text-sm text-brand-tint-foreground">
          {label(id)}
          <button type="button" aria-label={`Bỏ ${label(id)}`} onClick={(event) => { event.stopPropagation(); onChange(value.filter((x) => x !== id)); }}
            className="opacity-70 hover:text-destructive hover:opacity-100">
            <X className="size-3.5" />
          </button>
        </span>
      ))}
    </div>
  );
  return <VocabPicker options={options.filter((option) => !value.includes(option.value))} value="" placeholder={`${placeholder}…`}
    chips={chips || <></>} onChange={(id) => id && onChange([...value, id])} />;
}

const TRI_ITEMS: { id: Tri; label: string }[] = [
  { id: "yes", label: "Có" },
  { id: "no", label: "Không" },
  { id: "unknown", label: "Chưa rõ" },
];

export function TriState({ value, onChange, label }: { value: Tri; onChange: (v: Tri) => void; label: string }) {
  return (
    <div className="inline-flex overflow-hidden rounded-full border border-border" role="radiogroup" aria-label={label}>
      {TRI_ITEMS.map((i) => (
        <button
          key={i.id}
          type="button"
          role="radio"
          aria-checked={value === i.id}
          onClick={() => onChange(i.id)}
          className={cn(
            "px-2.5 py-0.5 text-xs transition-colors",
            value !== i.id && "text-muted-foreground hover:bg-muted",
            value === i.id && i.id === "yes" && "bg-brand text-brand-foreground",
            value === i.id && i.id === "no" && "bg-destructive/10 text-destructive",
            value === i.id && i.id === "unknown" && "bg-muted text-foreground"
          )}
        >
          {i.label}
        </button>
      ))}
    </div>
  );
}

// ô nhập có gợi ý (datalist): chọn từ danh mục hoặc gõ tự do
export function SuggestInput({ value, onChange, options, placeholder, className, ...rest }: {
  value: string;
  onChange: (v: string) => void;
  options: readonly string[];
  placeholder?: string;
  className?: string;
  "aria-label"?: string;
}) {
  const listId = useId();
  return (
    <>
      <Input list={listId} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className={cn("h-9", className)} {...rest} />
      <datalist id={listId}>
        {options.map((o) => (
          <option key={o} value={o} />
        ))}
      </datalist>
    </>
  );
}

export function TagInput({ value, onChange, options, placeholder }: { value: string[]; onChange: (v: string[]) => void; options: readonly string[]; placeholder?: string }) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const t = draft.trim();
    if (t && !value.includes(t)) onChange([...value, t]);
    setDraft("");
  };
  return (
    <div className="flex flex-col gap-2">
      <div
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            add();
          }
        }}
        onBlur={add}
      >
        <SuggestInput value={draft} onChange={setDraft} options={options} placeholder={placeholder} />
      </div>
      {value.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {value.map((t) => (
            <span key={t} className="inline-flex items-center gap-1 rounded-full border border-brand/40 bg-brand/10 px-2.5 py-0.5 text-xs text-brand">
              {t}
              <button type="button" aria-label={`Bỏ ${t}`} onClick={() => onChange(value.filter((x) => x !== t))} className="hover:text-destructive">
                <X className="size-3" />
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export function RowList<T extends { id: string }>({ title, hint, rows, onAdd, onRemove, children }: {
  title: string;
  hint?: string;
  rows: T[];
  onAdd: () => void;
  onRemove: (id: string) => void;
  children: (row: T) => React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1 text-sm font-semibold text-foreground">
          {title}
          {hint && <HintIcon content={hint} />}
        </h3>
        <Button type="button" variant="outline" size="sm" onClick={onAdd}>
          <Plus /> Thêm
        </Button>
      </div>
      {rows.length === 0 ? (
        <p className="rounded-xl border border-dashed border-border py-4 text-center text-xs text-muted-foreground">Chưa có</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {rows.map((row) => (
            <li key={row.id} className="flex items-start gap-2 rounded-xl border border-border bg-background p-3">
              {/* chia cột theo bề rộng của dòng, không theo màn hình: dòng nằm trong cột hẹp giữa hai thanh bên */}
              <div className="@container min-w-0 flex-1">{children(row)}</div>
              <Button type="button" variant="ghost" size="icon-sm" aria-label="Xoá dòng" onClick={() => onRemove(row.id)}>
                <Trash2 />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function patchRow<T extends { id: string }>(rows: T[], id: string, patch: Partial<T>): T[] {
  return rows.map((r) => (r.id === id ? { ...r, ...patch } : r));
}
