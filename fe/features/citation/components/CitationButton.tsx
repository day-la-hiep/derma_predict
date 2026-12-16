"use client";

import { useState } from "react";
import { BookOpen, ExternalLink, FileX, Loader2 } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { MarkdownMessage } from "@/features/chat/components/MarkdownMessage";
import { cn } from "@/lib/utils";
import { errorMessage } from "../api";
import { useCitationPassages, useCitationSource } from "../hooks";

export interface CitationRef {
  documentId: string;
  chunkId: string | null;
  pageStart: number | null;
  pageEnd: number | null;
}

// chunk lưu cả bảng markdown trên một dòng, các hàng cách nhau bằng "| |"
function restoreTables(text: string): string {
  return text
    .split("\n")
    .map((line) => {
      const separator = line.match(/\|(?:\s*:?-{3,}:?\s*\|)+/);
      if (!line.startsWith("|") || !separator) return line;
      const columns = separator[0].split("|").length - 2;
      const cells = line.split("|").slice(1);
      const rows: string[] = [];
      for (let i = 0; i + columns <= cells.length; i += columns + 1) {
        rows.push(`|${cells.slice(i, i + columns).join("|")}|`);
      }
      return `\n${rows.join("\n")}\n`;
    })
    .join("\n")
    .replaceAll("~", "\\~")
    // dấu * trước số là ký hiệu y khoa (HLA-C*06:02), không phải in nghiêng
    .replace(/\*(?=\d)/g, "\\*");
}

function Viewer({ label, ref_, pdfInTab, onClose }: { label: string; ref_: CitationRef; pdfInTab: boolean; onClose: () => void }) {
  const passages = useCitationPassages(ref_.documentId, ref_.pageStart, ref_.pageEnd, ref_.chunkId, true);
  const source = useCitationSource(ref_.documentId, ref_.pageStart, true);
  const [showAll, setShowAll] = useState(false);
  const all = passages.data?.passages ?? [];
  const cited = all.filter((p) => p.isCited);
  const shown = showAll || cited.length === 0 ? all : cited;
  const pdfUrl = source.data ? `${source.data.url}#page=${source.data.page ?? 1}` : null;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className={cn("flex max-h-[min(90vh,900px)] w-[95vw] flex-col gap-0 overflow-hidden p-0 sm:rounded-2xl", pdfInTab ? "max-w-2xl sm:max-w-2xl" : "h-[90vh] max-w-6xl sm:max-w-6xl")}>
        <DialogHeader className="border-b border-border px-6 py-4 text-left">
          <DialogTitle className="font-serif text-lg font-bold">{passages.data?.title || "Tài liệu trích dẫn"}</DialogTitle>
          <DialogDescription className="text-xs">
            {label}
            {ref_.pageStart ? ` · trang PDF ${ref_.pageStart}${ref_.pageEnd && ref_.pageEnd !== ref_.pageStart ? `–${ref_.pageEnd}` : ""}` : ""}
          </DialogDescription>
        </DialogHeader>
        <div className={cn("grid min-h-0 flex-1", !pdfInTab && "lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]")}>
          <div className="min-h-0 space-y-4 overflow-y-auto border-b border-border p-5 lg:border-b-0 lg:border-r">
            <h3 className="font-mono text-[10px] font-medium uppercase tracking-[0.15em] text-muted-foreground">{shown === all ? "Cả trang" : "Đoạn được trích dẫn"}</h3>
            {passages.isLoading ? (
              <div className="space-y-2">
                <Skeleton className="h-4 w-3/4 rounded" />
                <Skeleton className="h-24 w-full rounded" />
              </div>
            ) : passages.isError ? (
              <p className="text-sm text-destructive">{errorMessage(passages.error)}</p>
            ) : all.length > 0 ? (
              <>
                {shown.map((p) => (
                  <article key={p.chunkId} className={cn("overflow-x-auto text-sm [&_.prose]:text-sm [&_p]:whitespace-pre-line", shown === all && p.isCited && "rounded-md bg-brand-tint p-3")}>
                    <MarkdownMessage content={restoreTables(p.text)} />
                  </article>
                ))}
                {cited.length > 0 && cited.length < all.length && (
                  <Button variant="outline" size="sm" onClick={() => setShowAll(!showAll)}>
                    {showAll ? "Thu gọn" : "Xem cả trang"}
                  </Button>
                )}
              </>
            ) : (
              <p className="text-sm text-muted-foreground">Không tìm thấy đoạn văn bản tương ứng.</p>
            )}
          </div>
          {!pdfInTab && <div className="relative min-h-[24rem] bg-muted/30">
            {source.isLoading ? (
              <div className="flex h-full items-center justify-center text-xs text-muted-foreground">
                <Loader2 className="mr-2 size-4 animate-spin" /> Đang mở tài liệu…
              </div>
            ) : source.isError || !pdfUrl ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center text-muted-foreground">
                <FileX className="size-8 opacity-40" />
                <p className="text-sm">{source.isError ? errorMessage(source.error) : "Không mở được tệp tài liệu gốc."}</p>
              </div>
            ) : (
              <>
                <iframe key={pdfUrl} src={pdfUrl} title="Tài liệu gốc" className="size-full border-0" />
                <a
                  href={pdfUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="absolute right-3 top-3 inline-flex items-center gap-1 rounded-lg border border-border bg-background/90 px-2.5 py-1 text-xs text-muted-foreground shadow-sm backdrop-blur transition-colors hover:text-foreground"
                >
                  <ExternalLink className="size-3" /> Mở tab mới
                </a>
              </>
            )}
          </div>}
        </div>
        {pdfInTab && (
          <div className="flex items-center justify-end gap-3 border-t border-border px-6 py-3">
            {source.isError && <p className="text-xs text-destructive">{errorMessage(source.error)}</p>}
            {pdfUrl ? (
              <Button asChild variant="brand" size="sm">
                <a href={pdfUrl} target="_blank" rel="noreferrer"><ExternalLink /> Mở PDF · trang {source.data?.page ?? 1}</a>
              </Button>
            ) : (
              <Button variant="brand" size="sm" disabled><ExternalLink /> Mở PDF</Button>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

// Trích dẫn dạng nút: có `ref` thì bấm mở tài liệu gốc ở đúng trang kèm đoạn văn đã dẫn; không có (ca cũ) thì hiện chữ thường
export function CitationButton({ label, citation, pdfInTab = false }: { label: string; citation: CitationRef | null; pdfInTab?: boolean }) {
  const [open, setOpen] = useState(false);
  if (!citation) return <>{label}</>;
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="group inline-flex max-w-full items-center gap-1.5 rounded-md text-left text-brand underline-offset-2 transition-colors hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/40"
      >
        <BookOpen className="size-3 shrink-0" />
        <span className="truncate">{label}</span>
      </button>
      {open && <Viewer label={label} ref_={citation} pdfInTab={pdfInTab} onClose={() => setOpen(false)} />}
    </>
  );
}
