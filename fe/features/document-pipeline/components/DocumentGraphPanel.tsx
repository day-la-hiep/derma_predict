"use client";

import { useState } from "react";
import { ChevronRight, Loader2, LocateFixed, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";
import { errorMessage } from "../api";
import { useDocumentGraph, usePage } from "../hooks";
import type { QuoteSource } from "../quote-location";
import type { GraphEdge, GraphItem, GraphSuggestion, GraphTermChoice } from "../types";
import { EmptyState, Pager, selectCls } from "./bits";
import { PageChip } from "./PagePreview";

const actionNames = {
  map: "Chọn value cho tài liệu",
  synonym: "Thêm đồng nghĩa vào bộ value",
  new: "Thêm value mới",
  specialize: "Thêm vị trí con",
  compose: "Tách thành nhiều value",
  reject: "Bỏ các mục liên quan",
  insufficient: "Chưa đủ căn cứ, để sau",
} satisfies Record<GraphTermChoice["action"], string>;

const decisionLabels = {
  map: "Ánh xạ", synonym: "Đồng nghĩa", new: "Thêm mới", specialize: "Vị trí con",
  compose: "Tách", reject: "Loại bỏ", insufficient: "Để sau",
} satisfies Record<GraphTermChoice["action"], string>;

const kindNames: Record<string, string> = {
  Lesion: "Tổn thương", Descriptor: "Đặc điểm", BodySite: "Vị trí", Symptom: "Cơ năng", ClinicalSign: "Dấu hiệu khám",
  SystemicFinding: "Toàn thân", Disease: "Bệnh", Presentation: "Nhóm biểu hiện", Test: "Xét nghiệm", TestFinding: "Kết quả xét nghiệm",
  Exposure: "Tiếp xúc", Drug: "Thuốc", Allergen: "Dị nguyên", Pathogen: "Tác nhân", Context: "Ngữ cảnh",
  TriggerPattern: "Mẫu khởi phát", TestInterpretation: "Diễn giải xét nghiệm",
  Treatment: "Điều trị", CareAdvice: "Lời khuyên",
};
// Nút mẫu (điều trị, lời khuyên…) mang tên do LLM đặt, thường trùng tên thuốc/xét nghiệm bên trong: ghi kèm loại để không lẫn
const patternKinds = new Set(["Presentation", "Treatment", "CareAdvice", "TestInterpretation", "TriggerPattern"]);
const polarityNames: Record<string, string> = {
  present: "có", absent: "không có", supports: "ủng hộ", rules_out: "loại trừ", indicated: "chỉ định", contraindicated: "chống chỉ định",
};
const relationNames: Record<string, string> = {
  HAS_PRESENTATION: "Có biểu hiện", LESION: "Loại tổn thương", DESCRIPTOR: "Có đặc điểm", SITE: "Tại vị trí", WITH_SYMPTOM: "Kèm cơ năng",
  HAS_SITE: "Có vị trí", HAS_CLINICAL_SIGN: "Có dấu hiệu khám", HAS_SYSTEMIC_FINDING: "Có biểu hiện toàn thân",
  CAUSED_BY: "Do tác nhân",
  PART_OF: "Thuộc", IS_A: "Là một loại", IN_CONTEXT: "Trong ngữ cảnh",
  EXPOSURE: "Yếu tố tác động", RESULTS_IN: "Dẫn đến", CHARACTERIZES: "Đặc trưng cho",
  OF_TEST: "Của xét nghiệm", INDICATES: "Gợi ý bệnh", PRECURSOR_OF: "Có thể tiến triển thành bệnh",
  TREATS: "Điều trị bệnh", USES: "Dùng thuốc", ADVISED_FOR: "Khuyên cho bệnh", WORKUP: "Chỉ định xét nghiệm", DIFFERENTIAL_OF: "Phân biệt với",
};
const kindName = (kind: string) => kindNames[kind] ?? "Loại khác";
const nodeName = (kind: string, name: string) => patternKinds.has(kind) && name !== kindName(kind) ? `${kindName(kind)} · ${name}` : name;
const relationName = (relation: string) => relationNames[relation] ?? "Quan hệ khác";

const jobNames = { extract: "Trích graph", suggest: "Tạo đề xuất", apply: "Áp dụng", publish: "Nạp graph" };
const componentKinds = ["Lesion", "Descriptor", "BodySite", "Symptom"];
// Cùng danh sách với knowledge_service (standard_graph/reconcile.py): value mới phải chọn một mục
const aspects = ["màu", "hình dạng", "phân bố", "bề mặt", "bờ", "độ sâu", "mật độ", "chứa", "độ bền", "nền", "khác"];
const organs = ["toàn thân", "cơ xương khớp", "thận", "tim mạch", "phổi", "thần kinh", "tâm thần", "tiêu hoá", "gan", "huyết học",
  "hạch bạch huyết", "mắt", "khác"];
const selectClass = "h-9 w-full rounded-md border border-input bg-background px-2 text-sm";
const pageSize = 20;

function duration(seconds: number) {
  const total = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(total / 60);
  return minutes ? `${minutes} phút ${total % 60} giây` : `${total} giây`;
}

type ShownEdge = GraphEdge & { indexes: number[] };
const regimenFields = ["line", "route", "dose", "frequency", "duration", "note"];

// Giống consolidate.collapse_treatments: phác đồ một thuốc hiện thành cạnh thuốc → bệnh như trên graph; `indexes` là cạnh gốc
function collapseTreatments(edges: GraphEdge[], kinds: ReadonlyMap<string, string>,
  properties: ReadonlyMap<string, Record<string, unknown>>): ShownEdge[] {
  const shown = edges.map((edge, i) => ({ ...edge, indexes: [i] }));
  const collapsed: ShownEdge[] = [];
  const replaced = new Set<string>();
  for (const [ref, kind] of kinds) {
    if (kind !== "Treatment" || properties.get(ref)?.method) continue;
    const outgoing = shown.filter((edge) => edge.source === ref);
    const treats = outgoing.filter((edge) => edge.relation === "TREATS");
    const uses = outgoing.filter((edge) => edge.relation === "USES");
    if (outgoing.length !== 2 || treats.length !== 1 || uses.length !== 1) continue;
    replaced.add(ref);
    const regimen = regimenFields.map((field) => properties.get(ref)?.[field]).filter((value) => typeof value === "string" && value).join(" · ");
    collapsed.push({
      source: uses[0].target, relation: "TREATS", target: treats[0].target,
      properties: { ...treats[0].properties, ...(regimen ? { phac_do: regimen } : {}) }, indexes: [...treats[0].indexes, ...uses[0].indexes],
    });
  }
  return [...shown.filter((edge) => !replaced.has(edge.source)), ...collapsed];
}

function getSourceContent(item: GraphItem, diseaseNames: ReadonlyMap<string, string>) {
  const draft = item.draft && typeof item.draft === "object" ? item.draft : null;
  const names = new Map<string, string>();
  const kinds = new Map<string, string>();
  const properties = new Map<string, Record<string, unknown>>();
  const diseaseId = item.source.disease_id;
  let diseaseRef = diseaseId;
  if (Array.isArray(item.nodes)) {
    for (const node of item.nodes) {
      kinds.set(node.id, node.kind);
      properties.set(node.id, node);
      names.set(node.id, nodeName(node.kind, node.name_vi || node.label_vi || diseaseNames.get(node.id) || node.name_en || node.id));
    }
  }
  if (Array.isArray(draft?.nodes)) {
    for (const node of draft.nodes) {
      if (typeof node?.ref === "string" && typeof node.kind === "string") {
        const term = typeof node.term === "string" && node.term ? node.term : kindName(node.kind);
        if (node.kind === "Disease" && term === diseaseId) diseaseRef = node.ref;
        if (!item.nodes) {
          kinds.set(node.ref, node.kind);
          properties.set(node.ref, node.properties ?? {});
        }
        names.set(node.ref, nodeName(node.kind, diseaseNames.get(term) || term));
      }
    }
  }
  const edges = collapseTreatments((item.edges ?? (Array.isArray(draft?.edges) ? draft.edges : [])).filter(
    (edge) => typeof edge?.relation === "string" && typeof edge.source === "string" && typeof edge.target === "string"
  ), kinds, properties);
  const quote = item.quote ?? (typeof draft?.quote === "string" ? draft.quote : undefined);
  return { nameOf: (ref: string) => names.get(ref) ?? diseaseNames.get(ref) ?? ref, diseaseRef, edges, quote };
}

function SourceDetails({ item, content, error, focus }: {
  item: GraphItem; content: ReturnType<typeof getSourceContent>; error?: string; focus?: string[];
}) {
  const { nameOf, edges, quote } = content;
  return (
    <div className="min-w-0 space-y-2 text-xs">
      {quote && <blockquote className="border-l-2 border-border pl-3 leading-relaxed whitespace-pre-wrap text-foreground">{quote}</blockquote>}
      {item.more_quotes?.map((row, i) => (
        <blockquote key={i} className="border-l-2 border-dashed border-border pl-3 leading-relaxed whitespace-pre-wrap text-muted-foreground">
          <span className="mr-1 text-[11px]">Trích thêm{row.original_page ? ` · tr.${row.original_page}` : ""}:</span>{row.quote}
        </blockquote>
      ))}
      {error && <p className="break-words whitespace-pre-wrap text-destructive">{error}</p>}
      {!!item.unresolved?.length && <p className="text-muted-foreground">
        {item.unresolved.map((term) => `${kindName(term.kind)} · ${term.text}`).join(" / ")}
      </p>}
      {item.decision === "rejected" && <p className="text-xs text-muted-foreground">Đã bỏ</p>}
      {edges.length > 0 && <div className="rounded-lg border border-border">
        <Table aria-label="Các cạnh trong mục trích" className="min-w-88 table-fixed text-xs">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Chủ thể</TableHead>
              <TableHead scope="col">Quan hệ</TableHead>
              <TableHead scope="col">Đích</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {edges.map((edge, i) => (
              <TableRow key={i} className={cn((focus?.includes(edge.source) || focus?.includes(edge.target)) && "bg-brand/5 font-medium")}>
                <TableCell className="py-2 wrap-anywhere">{nameOf(edge.source)}</TableCell>
                <TableCell className="py-2 wrap-anywhere">
                  <span className="font-mono">{relationName(edge.relation)}</span>
                  {typeof edge.properties?.polarity === "string" && <span className="ml-1 text-muted-foreground">({polarityNames[edge.properties.polarity] ?? edge.properties.polarity})</span>}
                  {typeof edge.properties?.phac_do === "string" && <span className="block text-muted-foreground">{edge.properties.phac_do}</span>}
                  {edge.properties?.feature != null && <span className="block text-muted-foreground">{[edge.properties.feature].flat().join(" · ")}</span>}
                  {typeof edge.properties?.recommend === "string" && (
                    <span className="block text-muted-foreground">
                      {edge.properties.recommend === "avoid" ? "không khuyến cáo" : "nên làm"}
                      {["when", "purpose"].map((field) => typeof edge.properties?.[field] === "string" && ` · ${edge.properties[field]}`)}
                    </span>
                  )}
                </TableCell>
                <TableCell className="py-2 wrap-anywhere">{nameOf(edge.target)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>}
    </div>
  );
}

function RowToggle({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  return (
    <Button type="button" size="icon-xs" variant="ghost" aria-expanded={open} aria-label={open ? "Thu gọn chi tiết" : "Mở chi tiết"}
      onClick={(event) => { event.stopPropagation(); onToggle(); }}>
      <ChevronRight className={cn("size-3.5 text-muted-foreground transition-transform", open && "rotate-90")} />
    </Button>
  );
}

function FindQuoteButton({ item, quote, onLocate }: {
  item: GraphItem; quote?: string; onLocate: (source: QuoteSource) => void;
}) {
  const draftChunkId = item.draft?.chunk_id;
  const chunkId = typeof draftChunkId === "string" && /:c\d+$/.test(draftChunkId) ? draftChunkId : item.source.chunk_id;
  return (
    <Button type="button" size="icon-xs" variant="ghost" disabled={!quote?.trim()} aria-label="Tìm đoạn trích"
      title={quote?.trim() ? "Tìm đoạn trích trong văn bản" : "Mục này không có câu trích"}
      onClick={(event) => {
        event.stopPropagation();
        if (quote?.trim()) onLocate({ quote, chunkId, page: item.source.original_page });
      }}>
      <LocateFixed className="size-3.5 text-brand" />
    </Button>
  );
}

function GraphResultRow({ item, diseaseNames, error, previewPage, onPreview, onLocateQuote, open, onToggle }: {
  item: GraphItem; diseaseNames: ReadonlyMap<string, string>; error?: string; previewPage: number; onPreview: (page: number) => void;
  onLocateQuote: (source: QuoteSource) => void; open: boolean; onToggle: () => void;
}) {
  const content = getSourceContent(item, diseaseNames);
  const mainEdge = content.edges.find((edge) => edge.source === content.diseaseRef) ?? content.edges[0];
  const subject = mainEdge && content.nameOf(mainEdge.source);
  const target = mainEdge && content.nameOf(mainEdge.target);
  const section = item.source.section_title;
  const sections = section ? section.split(" > ") : [];
  const message = error || item.error;
  const status = error ? "Lỗi nạp" : item.status === "invalid" ? "Lỗi trích"
    : item.publication_status === "conflict" ? "Xung đột" : item.decision === "rejected" ? "Đã bỏ" : item.publication_status === "full" ? "Đã nạp" : item.status === "unresolved" ? "Chưa khớp" : "Đủ điều kiện";
  const unresolved = item.unresolved?.map((term) => term.text).join(" / ");
  return (
    <>
      <TableRow className="cursor-pointer" onClick={onToggle}>
        <TableCell className="px-2 py-2"><RowToggle open={open} onToggle={onToggle} /></TableCell>
        <TableCell className="max-w-0">
          <p className="truncate text-xs font-medium" title={section}>{sections.at(-1) || "—"}</p>
          <p className="truncate font-mono text-[11px] text-muted-foreground" title={item.source.chunk_id}>{item.source.chunk_id.split(":").at(-1)}</p>
        </TableCell>
        <TableCell className="whitespace-nowrap">
          <div className="flex items-center gap-1">
            <PageChip page={item.source.original_page} onOpen={onPreview} active={previewPage === item.source.original_page} />
            <FindQuoteButton item={item} quote={content.quote} onLocate={onLocateQuote} />
          </div>
        </TableCell>
        <TableCell className="max-w-0 text-xs">
          <p className={cn("font-medium", (error || item.status === "invalid") && "text-destructive")}>{status}</p>
          {message ? <p className="line-clamp-2 text-[11px] text-destructive" title={message}>{message}</p>
            : unresolved && <p className={cn("truncate text-[11px] text-muted-foreground", item.decision === "rejected" && "line-through")} title={unresolved}>{unresolved}</p>}
        </TableCell>
        <TableCell className="max-w-0 text-xs">
          <p className="line-clamp-2 wrap-anywhere" title={subject}>{subject || "—"}</p>
        </TableCell>
        <TableCell className="max-w-0 text-xs">
          <p className="wrap-anywhere font-mono">{mainEdge ? relationName(mainEdge.relation) : "—"}</p>
          {content.edges.length > 1 && <p className="text-[11px] text-muted-foreground">{content.edges.length} cạnh</p>}
        </TableCell>
        <TableCell className="max-w-0 text-xs">
          <p className="line-clamp-2 wrap-anywhere" title={target}>{target || "—"}</p>
        </TableCell>
        <TableCell className="max-w-0 whitespace-normal">
          <p className="line-clamp-2 text-xs text-muted-foreground">{content.quote || "—"}</p>
        </TableCell>
      </TableRow>
      {open && <TableRow className="bg-muted/30 hover:bg-muted/30">
        <TableCell colSpan={8} className="space-y-2 whitespace-normal">
          {sections.length > 1 && <p className="text-[11px] text-muted-foreground">{section}</p>}
          <SourceDetails item={item} content={content} error={message} />
        </TableCell>
      </TableRow>}
    </>
  );
}

function initialChoice(suggestion: GraphSuggestion): GraphTermChoice {
  return {
    key: suggestion.key,
    action: suggestion.error ? "map" : suggestion.action,
    target: suggestion.target ?? "",
    code: suggestion.code ?? "",
    name_vi: suggestion.name_vi || suggestion.texts[0] || "",
    name_en: suggestion.name_en || suggestion.term_en || "",
    aspect: suggestion.aspect ?? "",
    organ: suggestion.organ ?? "",
    compose: Array.isArray(suggestion.compose) && suggestion.compose.length ? suggestion.compose : [
      { kind: "Lesion", term: "" }, { kind: "Descriptor", term: "" },
    ],
  };
}

function SuggestionRow({ suggestion, items, diseaseNames, previewPage, onPreview, onLocateQuote, busy, onApply, open, onToggle }: {
  suggestion: GraphSuggestion; items: Map<string, GraphItem>; previewPage: number; onPreview: (page: number) => void;
  diseaseNames: ReadonlyMap<string, string>;
  onLocateQuote: (source: QuoteSource) => void; busy: boolean; onApply: (choice: GraphTermChoice) => void;
  open: boolean; onToggle: () => void;
}) {
  const [choice, setChoice] = useState(() => initialChoice(suggestion));
  const update = (data: Partial<GraphTermChoice>) => setChoice((current) => ({ ...current, ...data }));
  const action = choice.action;
  const target = action === "map" || action === "synonym" || action === "specialize";
  const newValue = action === "new" || action === "specialize";
  const active = suggestion.candidates.filter((item) => item.active);
  const catalog = suggestion.candidates.filter((item) => !item.active);
  const needsAspect = newValue && suggestion.kind === "Descriptor";
  const needsOrgan = action === "new" && suggestion.kind === "SystemicFinding";
  const valid = (!target || choice.target.trim()) && (!newValue || (choice.name_vi.trim() && choice.name_en.trim()))
    && (!needsAspect || choice.aspect) && (!needsOrgan || choice.organ)
    && (action !== "compose" || (choice.compose.length >= 2 && choice.compose.every((part) => part.term.trim())));
  const patchPart = (i: number, part: Partial<GraphTermChoice["compose"][number]>) =>
    update({ compose: choice.compose.map((row, index) => index === i ? { ...row, ...part } : row) });

  return (
    <>
      <TableRow className="cursor-pointer" onClick={onToggle}>
        <TableCell className="px-2 py-2"><RowToggle open={open} onToggle={onToggle} /></TableCell>
        <TableCell className="max-w-0"><p className="truncate text-xs font-medium" title={suggestion.texts.join(" / ")}>{suggestion.texts.join(" / ")}</p></TableCell>
        <TableCell className="text-xs text-muted-foreground">{kindName(suggestion.kind)}</TableCell>
        <TableCell className="text-right text-xs text-muted-foreground tabular-nums">{suggestion.count}</TableCell>
        <TableCell className="max-w-0 whitespace-normal">
          <p className={cn("line-clamp-2 text-xs", suggestion.error && "text-destructive")}>
            {suggestion.error ? "Cần xem lại" : actionNames[suggestion.action]}
          </p>
        </TableCell>
      </TableRow>
      {open && <TableRow className="bg-muted/30 hover:bg-muted/30">
        <TableCell colSpan={5} className="space-y-3 whitespace-normal">
          {suggestion.reason && <p className="text-sm text-muted-foreground">{suggestion.reason}</p>}
          {suggestion.error && <p className="text-xs text-destructive">{suggestion.error}</p>}
          {suggestion.examples.map((example) => {
            const item = items.get(example.candidate_id);
            if (!item) return null;
            const content = getSourceContent(item, diseaseNames);
            return <div key={item.id} className="space-y-2 rounded-lg border border-border bg-card p-3">
              <div className="flex items-start justify-between gap-2">
                <span className="text-[11px] text-muted-foreground">{item.source.section_title || item.source.chunk_id}</span>
                <div className="flex shrink-0 items-center gap-1">
                  <PageChip page={item.source.original_page} onOpen={onPreview} active={previewPage === item.source.original_page} />
                  <FindQuoteButton item={item} quote={content.quote} onLocate={onLocateQuote} />
                </div>
              </div>
              <SourceDetails item={item} content={content} focus={item.unresolved
                ?.filter((term) => term.kind === suggestion.kind && suggestion.texts.includes(term.text)).map((term) => term.ref)} />
            </div>;
          })}
          <form className="space-y-3" onSubmit={(event) => {
            event.preventDefault();
            if (valid && !busy) onApply({ ...choice, compose: action === "compose" ? choice.compose : [] });
          }}>
            <label className="block space-y-1 text-sm">
              <span>Quyết định</span>
              <select className={selectClass} value={action} onChange={(e) => update({ action: e.target.value as GraphTermChoice["action"], target: "" })}>
                {Object.entries(actionNames).filter(([key]) => key !== "specialize" || suggestion.kind === "BodySite")
                  .map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select>
            </label>
            {target && (
              <label className="block space-y-1 text-sm">
                <span>{action === "specialize" ? "Value vị trí cha" : "Value hiện có"}</span>
                {active.length > 0 && <select className={selectClass} aria-label="Ứng viên hiện có"
                  value={active.some((item) => item.id === choice.target) ? choice.target : ""} onChange={(e) => update({ target: e.target.value })}>
                  <option value="">Chọn ứng viên</option>
                  {active.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.id}</option>)}
                </select>}
                <Input value={choice.target} onChange={(e) => update({ target: e.target.value })} placeholder="ID value" />
              </label>
            )}
            {newValue && <>
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="text-sm">Tên tiếng Việt<Input value={choice.name_vi} onChange={(e) => update({ name_vi: e.target.value })} /></label>
                <label className="text-sm">Tên tiếng Anh<Input value={choice.name_en} onChange={(e) => update({ name_en: e.target.value })} /></label>
              </div>
              {needsAspect && <label className="block space-y-1 text-sm">Loại đặc điểm
                <select className={selectClass} value={choice.aspect} onChange={(e) => update({ aspect: e.target.value })}>
                  <option value="">Chọn loại</option>
                  {aspects.map((aspect) => <option key={aspect}>{aspect}</option>)}
                </select>
              </label>}
              {needsOrgan && <label className="block space-y-1 text-sm">Cơ quan
                <select className={selectClass} value={choice.organ} onChange={(e) => update({ organ: e.target.value })}>
                  <option value="">Chọn cơ quan</option>
                  {organs.map((organ) => <option key={organ}>{organ}</option>)}
                </select>
              </label>}
              <label className="block space-y-1 text-sm">Mã chuẩn
                <select className={selectClass} value={choice.code} onChange={(e) => {
                  const match = catalog.find((item) => item.id === e.target.value);
                  update({ code: e.target.value, ...(match ? { name_en: match.name } : {}) });
                }}>
                  <option value="">Dùng ID nội bộ</option>
                  {catalog.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.id}</option>)}
                </select>
              </label>
            </>}
            {action === "compose" && <div className="space-y-2">
              {choice.compose.map((part, i) => <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-center gap-2">
                <select className={selectClass} aria-label={`Loại thành phần ${i + 1}`} value={part.kind} onChange={(e) => patchPart(i, { kind: e.target.value })}>
                  {componentKinds.map((kind) => <option key={kind} value={kind}>{kindName(kind)}</option>)}
                </select>
                <Input aria-label={`Value thành phần ${i + 1}`} value={part.term} onChange={(e) => patchPart(i, { term: e.target.value })} placeholder="Tên hoặc ID" />
                <Button type="button" size="icon-sm" variant="ghost" aria-label="Bỏ thành phần" disabled={choice.compose.length <= 2}
                  onClick={() => update({ compose: choice.compose.filter((_, index) => i !== index) })}><X /></Button>
              </div>)}
              <Button type="button" size="sm" variant="outline" disabled={choice.compose.length >= 12}
                onClick={() => update({ compose: [...choice.compose, { kind: "Lesion", term: "" }] })}><Plus /> Thành phần</Button>
            </div>}
            <Button size="sm" type="submit" disabled={busy || !valid}>Áp dụng</Button>
          </form>
        </TableCell>
      </TableRow>}
    </>
  );
}

export function DocumentGraphPanel({ documentId, chunksReady, previewPage, onPreview, onLocateQuote }: {
  documentId: string; chunksReady: boolean; previewPage: number; onPreview: (page: number) => void;
  onLocateQuote: (source: QuoteSource) => void;
}) {
  const { graph, run, apply } = useDocumentGraph(documentId);
  const [view, setView] = useState<"all" | "review" | "invalid" | "published">("all");
  const [kindFilter, setKindFilter] = useState("");
  const [decisionFilter, setDecisionFilter] = useState("");
  const [page, setPage] = usePage(`${view}:${kindFilter}:${decisionFilter}`);
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  if (graph.isError && !graph.data) return <EmptyState title="Không tải được graph" hint={errorMessage(graph.error)}
    action={<Button variant="outline" onClick={() => graph.refetch()}>Thử lại</Button>} />;
  if (!graph.data) return <Skeleton className="h-56 rounded-xl" />;
  const data = graph.data;
  const job = data.job;
  const working = job?.status === "running" || job?.status === "queued";
  const busy = working || run.isPending || apply.isPending;
  const items = new Map(data.items.map((item) => [item.id, item]));
  const diseaseNames = new Map(Object.entries(data.disease_names ?? {}));
  for (const item of data.items) {
    for (const node of item.nodes ?? []) {
      const name = node.name_vi || node.name_en;
      if (node.kind === "Disease" && name && !diseaseNames.has(node.id)) diseaseNames.set(node.id, name);
    }
  }
  const publishErrors = Object.keys(data.publication_errors).length;
  const publishedItems = data.items.filter((item) => item.publication_status === "full");
  const rows = view === "all" ? data.items : view === "review"
    ? data.items.filter((item) => item.status === "unresolved")
    : view === "invalid"
      ? data.items.filter((item) => item.status === "invalid" || item.publication_status === "conflict" || item.id in data.publication_errors)
      : publishedItems;
  const showSuggestions = view === "review" && !!data.suggestion_id && data.suggestions.length > 0;
  const kinds = [...new Set(data.suggestions.map((suggestion) => suggestion.kind))].sort();
  const filteredSuggestions = data.suggestions.filter((suggestion) =>
    (!kindFilter || suggestion.kind === kindFilter) && (!decisionFilter || suggestion.action === decisionFilter)
  );
  const totalRows = showSuggestions ? filteredSuggestions.length : rows.length;
  const lastPage = Math.max(1, Math.ceil(totalRows / pageSize));
  const current = Math.min(page, lastPage);
  const offset = (current - 1) * pageSize;
  const visibleRows = rows.slice(offset, offset + pageSize);
  const visibleSuggestions = filteredSuggestions.slice(offset, offset + pageSize).map((suggestion) => ({
    key: `${data.suggestion_id}:${suggestion.key}`, suggestion,
  }));
  const rowKeys = showSuggestions ? visibleSuggestions.map(({ key }) => key) : visibleRows.map((item) => item.id);
  const allOpen = rowKeys.length > 0 && rowKeys.every((key) => expanded.has(key));
  const setRowsOpen = (keys: string[], open: boolean) => setExpanded((previous) => {
    const next = new Set(previous);
    for (const key of keys) {
      if (open) next.add(key);
      else next.delete(key);
    }
    return next;
  });

  return (
    <section className="flex max-h-[75dvh] min-h-64 min-w-0 flex-col overflow-hidden rounded-2xl border border-border bg-card xl:sticky xl:top-[4.5rem] xl:h-[calc(100vh-6rem)] xl:max-h-none" aria-label="Graph tài liệu">
      <div className="shrink-0 space-y-2 border-b border-border px-3 py-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Graph tài liệu</h2>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy || !chunksReady} onClick={() => run.mutate("extract")}>
              {working && job.action === "extract" && <Loader2 className="animate-spin" />} {data.units ? "Trích lại" : "Trích graph"}
            </Button>
            <Button size="sm" variant="outline" disabled={busy || !chunksReady || !data.counts.reviewable} onClick={() => run.mutate("suggest")}>Tạo đề xuất</Button>
            {data.counts.published < data.counts.candidate && <Button size="sm" variant="outline"
              disabled={busy || !chunksReady} onClick={() => run.mutate("publish")}>Nạp lại</Button>}
          </div>
        </div>
        {!chunksReady && <p className="text-sm text-muted-foreground">Xác nhận bước Chia đoạn để trích graph.</p>}
        {job && <div className="space-y-1 text-sm" role="status">
          <p>{jobNames[job.action]} · {({ queued: "Đang chờ worker", running: "Đang chạy", completed: "Hoàn tất", failed: "Thất bại" })[job.status]}
            {job.total != null && ` · ${job.done ?? 0}/${job.total} lô`}
            {working && job.eta_seconds != null && job.eta_seconds > 0 && ` · còn khoảng ${duration(job.eta_seconds)}`}
          </p>
          {working && !!job.total && <progress className="h-1.5 w-full accent-primary" value={job.done ?? 0} max={job.total} aria-label="Tiến độ trích graph" />}
          {job.error && <p className="break-words text-destructive">{job.error}</p>}
        </div>}
        {data.elapsed_seconds != null && <p className="text-xs text-muted-foreground">
          Lần trích gần nhất mất {duration(data.elapsed_seconds)}
          {data.llm_stats && ` · ${data.llm_stats.calls} lượt LLM · ${data.llm_stats.cache_hits} lượt dùng lại`}
        </p>}
        {data.failed_units.length > 0 && <p className="text-xs text-destructive">
          {data.failed_units.length} lô lỗi LLM · {data.failed_units.join(", ")}
        </p>}
      </div>
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2">
        <div className="flex flex-wrap gap-1" aria-label="Kết quả trích graph">
          {([{ id: "all", label: "Tất cả", count: data.items.length },
            { id: "review", label: "Thuật ngữ còn thiếu", count: data.counts.unresolved },
            { id: "invalid", label: "Lỗi", count: data.counts.invalid + publishErrors + data.items.filter((item) => item.publication_status === "conflict").length },
            { id: "published", label: "Đã nạp", count: publishedItems.length }] as const).map((tab) =>
            <Button key={tab.id} size="sm" variant={view === tab.id ? "secondary" : "ghost"} aria-pressed={view === tab.id}
              onClick={() => setView(tab.id)}>{tab.label} <span className="tabular-nums text-muted-foreground">{tab.count}</span></Button>
          )}
        </div>
        {totalRows > 0 && <Button size="sm" variant="outline" onClick={() => setRowsOpen(rowKeys, !allOpen)}
          title={allOpen ? "Thu gọn chi tiết các hàng trên trang này" : "Mở chi tiết các hàng trên trang này"}>
          {allOpen ? "Thu gọn tất cả" : "Mở tất cả"}
        </Button>}
        {view === "published" && <p className="w-full text-xs text-muted-foreground">Đã nạp {publishedItems.length} mục vào graph.</p>}
      </div>
      {showSuggestions && <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-3 py-2" aria-label="Lọc thuật ngữ">
        <label className="flex items-center gap-2 text-xs">
          Loại
          <select className={selectCls} value={kindFilter} onChange={(event) => setKindFilter(event.target.value)} aria-label="Lọc theo loại">
            <option value="">Tất cả loại</option>
            {kinds.map((kind) => <option key={kind} value={kind}>{kindName(kind)}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 text-xs">
          Quyết định
          <select className={selectCls} value={decisionFilter} onChange={(event) => setDecisionFilter(event.target.value)} aria-label="Lọc theo quyết định">
            <option value="">Tất cả quyết định</option>
            {Object.entries(decisionLabels).map(([action, label]) => <option key={action} value={action}>{label}</option>)}
          </select>
        </label>
        {(kindFilter || decisionFilter) && <Button size="sm" variant="ghost" onClick={() => { setKindFilter(""); setDecisionFilter(""); }}>Xoá lọc</Button>}
        <span className="ml-auto text-xs tabular-nums text-muted-foreground" role="status" aria-live="polite">{filteredSuggestions.length}/{data.suggestions.length} thuật ngữ</span>
      </div>}
      <div className="min-h-0 flex-1 overflow-auto">
        {totalRows === 0 ? (!working && <EmptyState title={showSuggestions ? "Không có thuật ngữ phù hợp" : {
          all: "Chưa có kết quả trích graph", review: "Không có thuật ngữ cần duyệt", invalid: "Không có lỗi", published: "Chưa có mục đã nạp",
        }[view]} />) : (
          <Table aria-label={showSuggestions ? "Đề xuất thuật ngữ" : "Các mục trích graph"}
            className={cn("table-fixed", showSuggestions ? "min-w-[30rem]" : "min-w-[54rem]")}>
            <TableHeader>
              {showSuggestions ? <TableRow>
                <TableHead scope="col" className="w-10"><span className="sr-only">Chi tiết</span></TableHead>
                <TableHead scope="col" className="w-[36%]">Thuật ngữ</TableHead>
                <TableHead scope="col" className="w-[23%]">Loại</TableHead>
                <TableHead scope="col" className="w-16 text-right">Lượt</TableHead>
                <TableHead scope="col">Đề xuất</TableHead>
              </TableRow> : <TableRow>
                <TableHead scope="col" className="w-10"><span className="sr-only">Chi tiết</span></TableHead>
                <TableHead scope="col" className="w-30">Mục</TableHead>
                <TableHead scope="col" className="w-28">Trang PDF</TableHead>
                <TableHead scope="col" className="w-28">Trạng thái</TableHead>
                <TableHead scope="col" className="w-24">Chủ thể</TableHead>
                <TableHead scope="col" className="w-32">Quan hệ</TableHead>
                <TableHead scope="col" className="w-24">Đích</TableHead>
                <TableHead scope="col">Câu trích</TableHead>
              </TableRow>}
            </TableHeader>
            <TableBody>
              {showSuggestions ? visibleSuggestions.map(({ key, suggestion }) =>
                <SuggestionRow key={key} suggestion={suggestion} items={items} diseaseNames={diseaseNames} previewPage={previewPage} onPreview={onPreview} busy={busy}
                  onLocateQuote={onLocateQuote} open={expanded.has(key)} onToggle={() => setRowsOpen([key], !expanded.has(key))}
                  onApply={(choice) => data.suggestion_id && apply.mutate({ suggestionId: data.suggestion_id, choices: [choice] })} />
              ) : visibleRows.map((item) => (
                <GraphResultRow key={item.id} item={item} diseaseNames={diseaseNames} error={data.publication_errors[item.id]} previewPage={previewPage} onPreview={onPreview}
                  onLocateQuote={onLocateQuote} open={expanded.has(item.id)} onToggle={() => setRowsOpen([item.id], !expanded.has(item.id))} />
              ))}
            </TableBody>
          </Table>
        )}
      </div>
      <Pager attached page={current} pageSize={pageSize} total={totalRows} onPage={setPage} />
    </section>
  );
}
