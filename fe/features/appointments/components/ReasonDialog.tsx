"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

const OTHER = "Lý do khác";

/** Chọn một lý do có sẵn (ghi thêm chi tiết nếu muốn); chọn "Lý do khác" thì bắt buộc ghi */
export function ReasonDialog({
  title,
  options,
  onSubmit,
  onClose,
}: {
  title: string;
  options: string[];
  onSubmit: (reason: string) => void;
  onClose: () => void;
}) {
  const [picked, setPicked] = useState("");
  const [note, setNote] = useState("");
  const isOther = picked === OTHER;
  const reason = isOther ? note.trim() : [picked, note.trim()].filter(Boolean).join(": ");
  const ready = picked && (!isOther || note.trim());
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <div className="flex flex-col gap-2" role="radiogroup" aria-label="Lý do">
          {[...options, OTHER].map((o) => (
            <button
              key={o}
              type="button"
              role="radio"
              aria-checked={picked === o}
              onClick={() => setPicked(o)}
              className={cn(
                "flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm transition-colors",
                picked === o ? "border-brand bg-brand/5 text-foreground" : "border-border text-muted-foreground hover:border-brand/60"
              )}
            >
              <span className={cn("size-3.5 shrink-0 rounded-full border", picked === o ? "border-4 border-brand" : "border-border")} />
              {o}
            </button>
          ))}
        </div>
        {picked && (
          <Textarea
            autoFocus={isOther}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={isOther ? "Ghi lý do huỷ" : "Ghi thêm chi tiết (không bắt buộc)"}
            maxLength={400}
            rows={2}
            aria-label="Chi tiết lý do"
          />
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Đóng
          </Button>
          <Button
            variant="brand"
            disabled={!ready}
            onClick={() => {
              onSubmit(reason);
              onClose();
            }}
          >
            Xác nhận huỷ
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
