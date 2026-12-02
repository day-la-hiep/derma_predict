"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { HintIcon } from "@/components/ui/hint";
import { Input } from "@/components/ui/input";
import { toast } from "sonner";
import { documentApi, errorMessage } from "../api";
import { STEP_INFO } from "../constants";
import type { Stage } from "../types";

interface Field {
  key: string;
  label: string;
  placeholder: string;
  hint: string;
}

const FIELDS: Partial<Record<Stage["stage_id"], Field>> = {
  ingest: {
    key: "pages",
    label: "Khoảng trang",
    placeholder: "vd 1-300",
    hint: "Chỉ áp dụng khi nhận dạng chữ từ ảnh. Để trống = đọc cả sách. Trang đã đọc ở lần trước không phải đọc lại.",
  },
};

/** Hộp thoại tùy chọn trước khi chạy một bước. Bước không có tùy chọn (chunk) chạy thẳng, không mở hộp này. */
export function hasRunOptions(id: Stage["stage_id"]): boolean {
  return FIELDS[id] !== undefined || id === "toc";
}

export function RunDialog({
  documentId,
  stage,
  open,
  onOpenChange,
  pending,
  onRun,
}: {
  documentId: string;
  stage: Stage;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  pending?: boolean;
  onRun: (options: Record<string, unknown>) => void;
}) {
  const field = FIELDS[stage.stage_id];
  const [value, setValue] = useState(field ? String(stage.options?.[field.key] ?? "") : "");
  const info = STEP_INFO[stage.stage_id];
  const [outline, setOutline] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const isToc = stage.stage_id === "toc";
  const start = async () => {
    if (outline) {
      setUploading(true);
      try {
        const saved = await documentApi.uploadOutline(documentId, outline);
        toast.success(`Đã lưu outline: ${saved.entries} mục.`);
      } catch (e) {
        toast.error(errorMessage(e));
        return;
      } finally {
        setUploading(false);
      }
    }
    onRun(field && value.trim() ? { [field.key]: value.trim() } : {});
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {stage.state === "not_started" ? "Bắt đầu" : "Làm lại"}: {info.label}
          </DialogTitle>
          <DialogDescription className="sr-only">{info.desc}</DialogDescription>
        </DialogHeader>
        {field && (
          <label className="block space-y-1">
            <span className="flex items-center gap-1 text-xs font-medium text-foreground">
              {field.label}
              <HintIcon content={`${field.hint} ${info.desc}`} />
            </span>
            <Input
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder={field.placeholder}
              className="h-9 rounded-xl font-mono text-sm"
              autoFocus
            />
          </label>
        )}
        {isToc && (
          <label className="block space-y-1">
            <span className="flex items-center gap-1 text-xs font-medium text-foreground">
              File outline cây mục (.md)
              <HintIcon content={`Mỗi dòng một mục: số dấu # là cấp, cuối dòng ghi trang PDF chứa tiêu đề, vd "## BỆNH CHỐC  p9". Để trống = dùng outline đã upload lần trước. ${info.desc}`} />
            </span>
            <Input
              type="file"
              accept=".md,.txt,text/markdown,text/plain"
              onChange={(e) => setOutline(e.target.files?.[0] ?? null)}
              className="h-9 rounded-xl text-sm"
            />
          </label>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={pending || uploading}>
            Hủy
          </Button>
          <Button disabled={pending || uploading} onClick={start}>
            {stage.state === "not_started" ? "Bắt đầu" : "Làm lại"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
