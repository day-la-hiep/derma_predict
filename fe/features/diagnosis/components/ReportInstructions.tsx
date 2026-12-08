"use client";

import { Textarea } from "@/components/ui/textarea";

export function ReportInstructions({ value, onChange, disabled }: { value: string; onChange: (value: string) => void; disabled?: boolean }) {
  return <label className="flex flex-col gap-2 text-xs font-medium text-muted-foreground">
    Yêu cầu tạo báo cáo
    <Textarea aria-label="Yêu cầu tạo báo cáo" value={value} maxLength={2000} disabled={disabled}
      placeholder="Ví dụ: viết ngắn gọn, tập trung biện luận và hướng dẫn chăm sóc tại nhà."
      onChange={(event) => onChange(event.target.value)} />
    <span className="text-[11px] font-normal">Không bắt buộc · định hướng nội dung, không thay thế dữ kiện khám. {value.length}/2000</span>
  </label>;
}
