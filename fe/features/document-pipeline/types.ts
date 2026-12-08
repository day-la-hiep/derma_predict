// Khớp DTO `core/app/dto/{request,response}/document.py`; wire dùng snake_case.
export type StageState =
  | "not_started"
  | "running"
  | "pending_review"
  | "approved"
  | "failed"
  | "cancelled"
  | "stale";
export type StepId = "ingest" | "toc" | "chunks" | "index";

export interface Progress {
  done: number;
  total: number;
  message: string;
}

export interface Stage {
  stage_id: StepId;
  title: string;
  deps: StepId[];
  uses_llm: boolean;
  state: StageState;
  started_at?: string | null;
  finished_at?: string | null;
  approved_at?: string | null;
  progress?: Progress | null;
  summary?: Record<string, unknown> | null;
  error?: string | null;
  options: Record<string, unknown>;
  /** bước phụ thuộc chưa được duyệt -> chưa chạy được */
  blocked_by: StepId[];
}

/** Khớp `FileDto` (`core/app/dto/common.py`), field theo `File` ở base. */
export interface FileRef {
  file_name: string;
  storage_key: string;
  content_type?: string | null;
  size?: number | null;
  created_at?: string | null;
  url?: string | null;
}

export interface Document {
  id: string;
  title: string;
  created_at?: string | null;
  /** file PDF gốc (khớp `File` ở base); null = chưa có */
  source_file?: FileRef | null;
  pdf_pages?: number | null;
  stages: Stage[];
  running_stage?: StepId | null;
}

export interface DocumentSummary {
  id: string;
  title: string;
  created_at?: string | null;
  pdf_pages?: number | null;
  file_size?: number | null;
  states: Record<StepId, StageState>;
}

export interface Settings {
  title: string;
}

export interface TocEntry {
  id: string;
  /** 0 part, 1 section, 2 mục/bệnh, 3 mục con */
  level: number;
  kind: "part" | "section" | "topic" | "sub";
  title: string;
  /** số trang IN của sách theo mục lục; null = không có (part/section thường không có số trang) */
  page_printed?: number | null;
  toc_page?: number | null;
  suspect?: boolean;
  suspect_reason?: string;
  edited?: boolean;
  added?: boolean;
  parent_id?: string | null;
  path: string[];
  /** trang PDF sau khi quy đổi bằng độ lệch */
  page?: number | null;
  anchor_line?: number | null;
  /** true = tìm thấy dòng tiêu đề của mục ở trang đó; false = chỉ biết trang theo mục lục */
  anchored?: boolean;
  /** trang quy đổi vượt quá số trang của bản PDF (bản trích): không thành chunk */
  out_of_range?: boolean;
}

/** Outline cây mục đã upload (`document/<id>/outline.md`) */
export interface Outline {
  text: string;
  entries: number;
}

export interface TocDoc {
  toc_pages: number[];
  pages_source: "user" | "llm" | string;
  entries: TocEntry[];
  /** trang PDF = trang in + offset; null = chưa xác định */
  offset?: number | null;
  offset_info: { source?: "user" | "auto"; matched?: number; votes?: Record<string, number>; support?: number };
  total_pages: number;
  anchored: number;
  warnings: string[];
}

export interface TocUpdate {
  items?: { id: string; title?: string; level?: number; page_printed?: number; clear_page?: boolean }[];
  deleted?: string[];
  added?: { title: string; level?: number; page_printed?: number; after_id?: string }[];
  offset?: number;
}

export interface Figure {
  figure_id: string;
  document_id: string;
  page: number;
  seq: number;
  /** [trái, trên, phải, dưới] trên trang PDF */
  bbox?: number[] | null;
  caption: string;
}

export interface FigureList {
  items: Figure[];
  total: number;
  page: number;
  page_size: number;
}

export interface Chunk {
  chunk_id: string;
  seq: number;
  text: string;
  context_text: string;
  toc_path: string[];
  toc_node_ids: string[];
  /** ảnh nằm trong khoảng trang của chunk */
  figure_ids: string[];
  level: number;
  /** khoảng trang PDF theo mục lục của mục chứa chunk */
  pages_hint: [number, number] | null;
  /** mục chưa neo được dòng: ranh giới chỉ chính xác tới cấp trang */
  boundary: boolean;
  suspect: boolean;
  page_start: number;
  page_end: number;
  page_printed_start: number;
  page_printed_end: number;
  tokens: number;
  chars: number;
  review_reason?: string | null;
}

export interface ChunkList {
  items: Chunk[];
  total: number;
  page: number;
  page_size: number;
  counts: { all?: number; review?: number; tokens?: number; per_node?: Record<string, number> };
}

export interface SourcePage {
  page: number;
  page_printed: number;
  header: string;
  text: string;
  noise: boolean;
  noise_reason?: string | null;
  noise_score: number;
}


export type GraphAction = "extract" | "suggest" | "apply" | "publish";
export type GraphJob = {
  id: string;
  action: GraphAction;
  status: "queued" | "running" | "completed" | "failed";
  done?: number;
  total?: number;
  elapsed_seconds?: number;
  eta_seconds?: number | null;
  error?: string;
};

export type GraphItem = {
  publication_status?: "full" | "none" | "conflict";
  id: string;
  status: "candidate" | "unresolved" | "invalid";
  decision: "approved" | "pending" | "rejected";
  quote?: string;
  // đoạn trích thêm ở chỗ khác cùng quyển (tiêu đề nhóm, câu nêu điều kiện); `before` = đứng trước đoạn chính khi đọc
  more_quotes?: { chunk_id: string; quote: string; before: boolean; original_page?: number }[];
  source: { original_page: number; chunk_id: string; section_title: string; disease_id?: string | null };
  error?: string;
  draft?: {
    quote?: string; chunk_id?: string; nodes?: { ref: string; term?: string; kind: string; properties?: Record<string, unknown> }[];
    edges?: GraphEdge[];
  } | null;
  // node mẫu (Treatment…) mang thêm thuộc tính phác đồ (route, dose…)
  nodes?: ({ id: string; kind: string; name_vi?: string; label_vi?: string; name_en?: string } & Record<string, unknown>)[];
  edges?: GraphEdge[];
  unresolved?: { ref: string; kind: string; text: string; matches: string[] }[];
};

export type GraphEdge = {
  source: string;
  relation: string;
  target: string;
  properties: Record<string, unknown>;
};

export type GraphTermChoice = {
  key: string;
  action: "map" | "synonym" | "new" | "specialize" | "compose" | "reject" | "insufficient";
  target: string;
  code: string;
  name_vi: string;
  name_en: string;
  aspect: string;
  organ: string;
  compose: { kind: string; term: string }[];
};

export type GraphSuggestion = GraphTermChoice & {
  kind: string;
  count: number;
  texts: string[];
  term_en: string;
  error: string;
  reason: string;
  examples: { candidate_id: string; quote: string }[];
  candidates: { id: string; name: string; active: boolean; source: string; synonyms: string[] }[];
};

export type DocumentGraph = {
  job: GraphJob | null;
  suggestion_id: string | null;
  suggestions: GraphSuggestion[];
  disease_names?: Record<string, string>;
  counts: Record<"candidate" | "unresolved" | "invalid" | "published" | "reviewable", number>;
  items: GraphItem[];
  publication_errors: Record<string, string>;
  failed_units: string[];
  units: number | null;
  elapsed_seconds: number | null;
  llm_stats: { calls: number; cache_hits: number; failures: number } | null;
};
