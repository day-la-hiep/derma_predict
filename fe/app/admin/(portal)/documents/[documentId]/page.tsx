"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Loader2, PanelRightOpen, Settings2 } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { Topbar } from "@/components/layout/sidebar-shell";
import { EmptyState, StateBadge } from "@/features/document-pipeline/components/bits";
import { errorMessage, documentApi } from "@/features/document-pipeline/api";
import { ChunkBrowser } from "@/features/document-pipeline/components/ChunkBrowser";
import { DocumentGraphPanel } from "@/features/document-pipeline/components/DocumentGraphPanel";
import { FigureBrowser } from "@/features/document-pipeline/components/FigureBrowser";
import { PagePreview } from "@/features/document-pipeline/components/PagePreview";
import { hasRunOptions, RunDialog } from "@/features/document-pipeline/components/RunDialog";
import { SettingsDialog } from "@/features/document-pipeline/components/SettingsDialog";
import { StagePanel } from "@/features/document-pipeline/components/StagePanel";
import { TocEditor } from "@/features/document-pipeline/components/TocEditor";
import { STEP_INFO, STEP_ORDER } from "@/features/document-pipeline/constants";
import { useDocument, useData, useStageActions } from "@/features/document-pipeline/hooks";
import { locateQuote, type QuoteSource } from "@/features/document-pipeline/quote-location";
import type { Document, Stage, StepId, TocEntry } from "@/features/document-pipeline/types";

const HAS_RESULT = ["pending_review", "approved", "stale"];

/** Một dòng tóm tắt dưới tên bước trên thanh các bước. */
function stepLine(stage: Stage): string {
  const s = stage.summary ?? {};
  if (stage.state === "running") return stage.progress?.message || "đang xử lý";
  if (!HAS_RESULT.includes(stage.state)) return "chưa có kết quả";
  if (stage.stage_id === "ingest") return `${s.pages ?? "?"} trang`;
  if (stage.stage_id === "toc") return `${s.entries ?? "?"} mục`;
  if (stage.stage_id === "chunks") return `${s.chunks ?? "?"} đoạn`;
  return `${s.points ?? "?"} đoạn đã lưu`;
}

const PREVIEW_KEY = "derma.document.previewCollapsed";

function StepButton({ id, doc, step, onPick }: { id: StepId; doc: Document; step: StepId; onPick: (s: StepId) => void }) {
  const stage = doc.stages.find((s) => s.stage_id === id) as Stage;
  const Icon = STEP_INFO[id].icon;
  const active = id === step;
  return (
    <button
      type="button"
      onClick={() => onPick(id)}
      aria-current={active ? "step" : undefined}
      className={cn(
        "flex w-full cursor-pointer items-center gap-3 rounded-2xl border p-3 text-left transition-colors",
        active ? "border-brand/50 bg-card bg-linear-to-b from-brand/5 to-brand/5" : "border-border bg-card hover:border-brand/30"
      )}
    >
      <span
        className={cn(
          "flex size-9 shrink-0 items-center justify-center rounded-xl",
          stage.state === "approved" ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400" : "bg-muted text-muted-foreground",
          active && stage.state !== "approved" && "bg-brand/10 text-brand"
        )}
      >
        <Icon className="size-4" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2">
          <span className="font-mono text-[10px] text-muted-foreground">{STEP_ORDER.indexOf(id) + 1}</span>
          <span className="truncate text-sm font-semibold tracking-tight text-foreground">{STEP_INFO[id].label}</span>
        </span>
        <span className="mt-0.5 block truncate text-[11px] text-muted-foreground">{stepLine(stage)}</span>
      </span>
      <StateBadge state={stage.state} />
    </button>
  );
}

// ô lưới (cột, hàng) của từng bước: ingest/toc song song -> chunks -> index
const FLOW_CELLS: Record<StepId, string> = {
  ingest: "col-start-1 row-start-1",
  toc: "col-start-1 row-start-2",
  chunks: "col-start-2 row-span-2 row-start-1 self-center",
  index: "col-start-3 row-span-2 row-start-1 self-center",
};

// cạnh phụ thuộc, toạ độ % theo tâm ô (3 cột, 2 hàng); khớp `deps` ở `app/models/document_stage.py`
const FLOW_EDGES = [
  "M16.7 25 C33.3 25 33.3 50 50 50",
  "M16.7 75 C33.3 75 33.3 50 50 50",
  "M50 50 L83.3 50",
];

function Stepper({ doc, step, onPick }: { doc: Document; step: StepId; onPick: (s: StepId) => void }) {
  return (
    <nav aria-label="Các bước xử lý">
      <div className="relative hidden xl:block">
        <svg className="pointer-events-none absolute inset-0 size-full text-border" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
          {FLOW_EDGES.map((d) => (
            <path key={d} d={d} fill="none" stroke="currentColor" strokeWidth={2} vectorEffect="non-scaling-stroke" />
          ))}
        </svg>
        <ol className="relative grid grid-cols-3 grid-rows-2">
          {STEP_ORDER.map((id) => (
            <li key={id} className={cn("px-4 py-1.5", FLOW_CELLS[id])}>
              <StepButton id={id} doc={doc} step={step} onPick={onPick} />
            </li>
          ))}
        </ol>
      </div>
      <ol className="grid gap-2 sm:grid-cols-2 xl:hidden">
        {STEP_ORDER.map((id) => (
          <li key={id}>
            <StepButton id={id} doc={doc} step={step} onPick={onPick} />
          </li>
        ))}
      </ol>
    </nav>
  );
}

function defaultStep(doc: Document): StepId {
  if (doc.running_stage) return doc.running_stage;
  return STEP_ORDER.find((id) => doc.stages.find((s) => s.stage_id === id)?.state !== "approved") ?? "chunks";
}

export default function TocDocumentPage({ params, searchParams }: {
  params: Promise<{ documentId: string }>;
  searchParams: Promise<{ view?: string }>;
}) {
  const { documentId } = use(params);
  const graphView = use(searchParams).view === "graph";
  const documentQuery = useDocument(documentId);
  const { run, cancel, approve } = useStageActions(documentId);
  const [picked, setPicked] = useState<StepId | null>(null);
  const [previewPage, setPreviewPage] = useState<number | null>(null);
  const [previewView, setPreviewView] = useState<"image" | "text">("image");
  const [quoteSource, setQuoteSource] = useState<QuoteSource | null>(null);
  const activeQuote = graphView ? quoteSource : null;
  const queryClient = useQueryClient();
  const quoteLocation = useQuery({
    queryKey: ["toc", documentId, "quote-location", activeQuote],
    enabled: !!activeQuote,
    queryFn: ({ signal }) => activeQuote ? locateQuote(queryClient, documentId, activeQuote, signal) : [],
    staleTime: 60_000,
    retry: false,
  });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [runOpen, setRunOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  // thu gọn khung xem trang nhớ theo trình duyệt (trang chỉ render ở client sau AccessGate)
  const [previewCollapsed, setPreviewCollapsedState] = useState(() => {
    try {
      return localStorage.getItem(PREVIEW_KEY) === "1";
    } catch {
      return false;
    }
  });
  const setPreviewCollapsed = (v: boolean) => {
    setPreviewCollapsedState(v);
    try {
      localStorage.setItem(PREVIEW_KEY, v ? "1" : "0");
    } catch {
      // trình duyệt chặn lưu trữ: vẫn thu gọn được trong phiên này
    }
  };

  const data = documentQuery.data;
  const tocStage = data?.stages.find((s) => s.stage_id === "toc");
  const tocReady = Boolean(tocStage && HAS_RESULT.includes(tocStage.state));
  const toc = useData(documentId, "toc", {}, () => documentApi.toc(documentId), tocReady);

  if (documentQuery.isError) {
    return (
      <EmptyState
        title="Không mở được sách"
        hint={errorMessage(documentQuery.error)}
        action={
          <Button variant="outline" asChild>
            <Link href="/admin/documents">Về danh sách</Link>
          </Button>
        }
      />
    );
  }
  if (!data) return <Skeleton className="h-96 rounded-2xl" />;

  const step = picked ?? defaultStep(data);
  const stage = data.stages.find((s) => s.stage_id === step) as Stage;
  const hasResult = HAS_RESULT.includes(stage.state);
  const busy = run.isPending || cancel.isPending || approve.isPending;
  const runningName = data.running_stage ? STEP_INFO[data.running_stage].label : null;
  const nextStep = STEP_ORDER[STEP_ORDER.indexOf(step) + 1];

  const selected = toc.data?.entries.find((e) => e.id === selectedId) ?? null;
  const page = previewPage ?? quoteLocation.data?.[0]?.page ?? activeQuote?.page ?? selected?.page
    ?? (step === "toc" ? toc.data?.toc_pages[0] : undefined) ?? 1;
  const caption =
    !graphView && step === "toc" && selected ? (
      <>
        <span className="font-medium text-foreground">{selected.title}</span> · trang in {selected.page_printed ?? "—"}
        {selected.page != null && selected.page === page && (
          <>
            {" "}→ trang {selected.page} trong file · {selected.anchored ? "đã định vị" : "chưa định vị"}
          </>
        )}
      </>
    ) : !graphView && step === "toc" && toc.data?.toc_pages.includes(page) ? (
      "Trang mục lục"
    ) : undefined;

  const pick = (s: StepId) => {
    setPicked(s);
    setPreviewPage(null);
  };
  const onSelectEntry = (e: TocEntry) => {
    setSelectedId(e.id);
    setPreviewPage(e.page ?? null);
  };
  const startRun = () => (hasRunOptions(step) ? setRunOpen(true) : run.mutate({ stage: step }));
  const onLocateQuote = (source: QuoteSource) => {
    setQuoteSource(source);
    setPreviewPage(null);
    setPreviewView("text");
    setPreviewCollapsed(false);
  };
  const quoteFeedback = activeQuote && (quoteLocation.isPending ? "Đang tìm đoạn trích…"
    : quoteLocation.isError ? `Không tìm được đoạn trích. ${errorMessage(quoteLocation.error)}`
    : quoteLocation.data?.length === 0 ? "Không tìm thấy đoạn trích trong văn bản trang nguồn." : undefined);

  return (
    <div className="space-y-5">
      <Topbar>
        <Button variant="ghost" size="icon-sm" asChild aria-label="Về danh sách sách" title="Về danh sách sách">
          <Link href="/admin/documents">
            <ArrowLeft />
          </Link>
        </Button>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-base font-semibold tracking-tight text-foreground">{data.title}</h1>
          <p className="flex flex-wrap items-center gap-x-3 font-mono text-[10px] text-muted-foreground">
            <span className="truncate">{documentId}</span>
            {data.pdf_pages != null && <span>{data.pdf_pages} trang</span>}
            {runningName && (
              <span className="inline-flex items-center gap-1 text-brand">
                <Loader2 className="size-3 animate-spin" /> đang xử lý: {runningName}
              </span>
            )}
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => setSettingsOpen(true)}>
          <Settings2 /> Cài đặt
        </Button>
      </Topbar>

      <nav className="flex gap-2" aria-label="Xử lý tài liệu">
        <Button size="sm" asChild variant={graphView ? "ghost" : "secondary"}>
          <Link href={`/admin/documents/${encodeURIComponent(documentId)}`} aria-current={!graphView ? "page" : undefined}>Tài liệu</Link>
        </Button>
        <Button size="sm" asChild variant={graphView ? "secondary" : "ghost"}>
          <Link href={`/admin/documents/${encodeURIComponent(documentId)}?view=graph`} aria-current={graphView ? "page" : undefined}>Graph</Link>
        </Button>
      </nav>
      {!graphView && <Stepper doc={data} step={step} onPick={pick} />}

      <div className={cn("grid items-start gap-5", previewCollapsed ? "xl:grid-cols-[minmax(0,1fr)_3rem]" : "xl:grid-cols-[minmax(0,1fr)_26rem]")}>
        <div className="min-w-0 space-y-4">
          {graphView ? <DocumentGraphPanel
            documentId={documentId}
            chunksReady={data.stages.some((entry) => entry.stage_id === "chunks" && entry.state === "approved")}
            previewPage={page}
            onPreview={(p) => { setQuoteSource(null); setPreviewPage(p); setPreviewCollapsed(false); }}
            onLocateQuote={onLocateQuote}
          /> : <>
          <StagePanel
            stage={stage}
            busy={busy}
            anotherRunning={Boolean(data.running_stage) && data.running_stage !== step}
            onRun={startRun}
            onCancel={() => cancel.mutate(step)}
            onApprove={() => approve.mutate(step)}
            onNext={nextStep ? () => pick(nextStep) : undefined}
          />

          {step === "ingest" && hasResult && <FigureBrowser documentId={documentId} onPreview={(p) => setPreviewPage(p)} />}
          {step === "toc" &&
            (hasResult && toc.data ? (
              <TocEditor documentId={documentId} doc={toc.data} selectedId={selectedId} onSelect={onSelectEntry} onPreview={(p) => setPreviewPage(p)} />
            ) : (
              !["running"].includes(stage.state) && (
                <EmptyState
                  title="Chưa đọc mục lục"
                  hint="Nhấn Bắt đầu và chọn file outline cây mục của sách."
                />
              )
            ))}
          {step === "index" && !hasResult && stage.state !== "running" && (
            <EmptyState
              title="Chưa lưu vào kho tri thức"
              hint="Làm sau khi đã xác nhận Chia đoạn."
            />
          )}
          {step === "chunks" &&
            (hasResult ? (
              <ChunkBrowser documentId={documentId} toc={toc.data} previewPage={page} onPreview={(p) => setPreviewPage(p)} />
            ) : (
              stage.state !== "running" && (
                <EmptyState title="Chưa có đoạn nội dung" hint="Làm sau khi đã xác nhận Đọc nội dung và Mục lục." />
              )
            ))}
          </>}
        </div>

        {data.source_file &&
          (previewCollapsed ? (
            <button
              type="button"
              onClick={() => setPreviewCollapsed(false)}
              aria-label="Mở khung xem trang"
              title="Mở khung xem trang"
              className="flex h-12 w-full cursor-pointer items-center justify-center gap-2 rounded-2xl border border-border bg-card text-xs font-medium text-muted-foreground transition-colors hover:border-brand/40 hover:text-foreground xl:sticky xl:top-[4.5rem] xl:h-40 xl:w-12 xl:flex-col"
            >
              <PanelRightOpen className="size-4" />
              <span className="xl:[writing-mode:vertical-rl]">Xem trang</span>
            </button>
          ) : (
            <div className="h-[32rem] xl:sticky xl:top-[4.5rem] xl:h-[calc(100vh-6rem)]">
              <PagePreview
                documentId={documentId}
                page={page}
                total={data.pdf_pages}
                caption={caption}
                highlightLine={!graphView && selected && selected.page === page && selected.anchored ? selected.anchor_line : null}
                quoteSource={activeQuote}
                quoteRange={quoteLocation.data?.find((range) => range.page === page)}
                quoteFeedback={quoteFeedback || undefined}
                view={previewView}
                onView={setPreviewView}
                onPage={setPreviewPage}
                onCollapse={() => setPreviewCollapsed(true)}
              />
            </div>
          ))}
      </div>

      <RunDialog
        documentId={documentId}
        key={`${step}-${runOpen}`}
        stage={stage}
        open={runOpen}
        onOpenChange={setRunOpen}
        pending={run.isPending}
        onRun={(options) => {
          setRunOpen(false);
          run.mutate({ stage: step, options });
        }}
      />
      <SettingsDialog documentId={documentId} open={settingsOpen} onOpenChange={setSettingsOpen} />
    </div>
  );
}
