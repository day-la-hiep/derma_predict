import {
  CircleDot,
  Activity,
  Microscope,
  History,
  Pill,
  AlertTriangle,
  ImageIcon,
  HelpCircle,
  type LucideIcon,
} from "lucide-react";
import type { ClinicalFactType, FactOrigin, Urgency } from "./types";

/** Cấu hình hiển thị theo loại Dữ kiện lâm sàng (bám sát cột clinical_facts.fact_type trong DB) */
export interface FactTypeConfig {
  label: string;
  hint: string;
  icon: LucideIcon;
  colorClass: string;
}

export const FACT_TYPE_CONFIG: Record<ClinicalFactType, FactTypeConfig> = {
  symptom: {
    label: "Triệu chứng",
    hint: "Triệu chứng bệnh nhân mô tả: ngứa, đau, rát, thời gian xuất hiện...",
    icon: Activity,
    colorClass:
      "bg-brand/10 text-brand border-brand/40",
  },
  lesion: {
    label: "Tổn thương",
    hint: "Đặc điểm tổn thương da: vị trí, hình dạng, màu sắc, kích thước.",
    icon: Microscope,
    colorClass:
      "bg-destructive/10 text-destructive border-destructive/40",
  },
  history: {
    label: "Tiền sử",
    hint: "Tiền sử bệnh và diễn tiến của tình trạng hiện tại.",
    icon: History,
    colorClass:
      "bg-coral/10 text-coral border-coral/40",
  },
  medication: {
    label: "Thuốc",
    hint: "Thuốc bệnh nhân đang dùng hoặc đã dùng.",
    icon: Pill,
    colorClass:
      "bg-success/10 text-success border-success/40",
  },
  allergy: {
    label: "Dị ứng",
    hint: "Dị ứng thuốc, thức ăn hoặc chất tiếp xúc đã ghi nhận.",
    icon: AlertTriangle,
    colorClass:
      "bg-warning/10 text-warning border-warning/40",
  },
  image_finding: {
    label: "Ảnh (AI)",
    hint: "Nhận định AI từ ảnh bệnh nhân gửi. Chỉ là gợi ý, không phải chẩn đoán y khoa.",
    icon: ImageIcon,
    colorClass:
      "bg-brand/10 text-brand border-brand/40",
  },
  other: {
    label: "Khác",
    hint: "Thông tin khác trích xuất từ hội thoại.",
    icon: HelpCircle,
    colorClass:
      "bg-muted text-foreground border-border",
  },
};

/** Mức khẩn cấp bác sĩ chốt cho báo cáo kết luận */
export const URGENCY_CONFIG: Record<Urgency, { label: string; hint: string; badgeClass: string }> = {
  emergency: {
    label: "Khẩn",
    hint: "Cần khám trực tiếp ngay.",
    badgeClass: "border-destructive/40 bg-destructive/10 text-destructive",
  },
  few_days: {
    label: "Vài ngày",
    hint: "Nên khám trực tiếp trong vài ngày tới.",
    badgeClass:
      "border-warning/40 bg-warning/10 text-warning",
  },
  monitor: {
    label: "Theo dõi",
    hint: "Theo dõi tại nhà, tái khám khi có thay đổi.",
    badgeClass: "border-border bg-muted text-muted-foreground",
  },
};

export const URGENCY_ORDER: Urgency[] = ["emergency", "few_days", "monitor"];

/** Nguồn gốc dữ kiện trong phiếu đã chốt */
export const FACT_ORIGIN_CONFIG: Record<FactOrigin, { label: string; hint: string; badgeClass: string }> = {
  patient_reported: {
    label: "Bệnh nhân khai",
    hint: "Bệnh nhân tự kể trong hội thoại.",
    badgeClass: "border-brand/40 bg-brand/10 text-brand",
  },
  ai_inferred: {
    label: "AI suy ra",
    hint: "AI suy ra (vd từ ảnh) — chỉ là giả thuyết, không phải chẩn đoán y khoa.",
    badgeClass:
      "border-brand/40 bg-brand/10 text-brand",
  },
  doctor_observed: {
    label: "Bác sĩ ghi nhận",
    hint: "Bác sĩ ghi nhận khi khám, không có tin nhắn gốc.",
    badgeClass:
      "border-success/40 bg-success/10 text-success",
  },
  doctor_corrected: {
    label: "Bác sĩ sửa",
    hint: "Bác sĩ sửa lại dữ kiện có sẵn; nguồn là tin gốc của dữ kiện ban đầu.",
    badgeClass:
      "border-coral/40 bg-coral/10 text-coral",
  },
};

/** Lọc theo thời gian ở màn Lịch sử khám (ngày; null = tất cả) */
export const TIME_FILTERS: { days: number | null; label: string }[] = [
  { days: 7, label: "7 ngày" },
  { days: 30, label: "30 ngày" },
  { days: 90, label: "90 ngày" },
  { days: null, label: "Tất cả" },
];

/* ────────── Patient Journey Graph Config ────────── */

export interface JourneyNodeConfig {
  label: string;
  hint: string;
  icon: LucideIcon;
  badgeClass: string;
  colorClass: string;
  dotColor: string;
}

export const DEFAULT_JOURNEY_NODE_CONFIG: JourneyNodeConfig = {
  label: "Thực thể",
  hint: "Nút dữ liệu trên đồ thị tri thức",
  icon: CircleDot,
  badgeClass: "border-border bg-muted text-muted-foreground",
  colorClass: "border-border bg-muted text-muted-foreground",
  dotColor: "#64748b",
};

export const JOURNEY_NODE_CONFIG: Record<string, JourneyNodeConfig> = {
  Patient: { ...DEFAULT_JOURNEY_NODE_CONFIG, label: "Bệnh nhân", hint: "Hồ sơ bệnh nhân", dotColor: "#0284c7" },
  PtPresentation: { ...DEFAULT_JOURNEY_NODE_CONFIG, label: "Biểu hiện", hint: "Nhóm dữ kiện cùng biểu hiện", dotColor: "#9333ea" },
  PtTriggerEvent: { ...DEFAULT_JOURNEY_NODE_CONFIG, label: "Phơi nhiễm", hint: "Sự kiện phơi nhiễm đã ghi nhận", dotColor: "#d97706" },
  Disease: { ...DEFAULT_JOURNEY_NODE_CONFIG, label: "Bệnh", hint: "Bệnh trong kho tri thức", dotColor: "#e11d48" },
};

export const JOURNEY_EDGE_CONFIG: Record<string, { label: string; strokeColor: string; dashed?: boolean }> = {
  HAS_PRESENTATION: { label: "Biểu hiện", strokeColor: "#9333ea" },
  // tổn thương cũ -> trạng thái mới của chính nó (mụn nước -> vảy tiết)
  EVOLVES_TO: { label: "Diễn tiến", strokeColor: "#9333ea", dashed: true },
  LESION: { label: "Tổn thương", strokeColor: "#db2777" },
  COLOR: { label: "Màu", strokeColor: "#0d9488" },
  CONFIGURATION: { label: "Hình dạng", strokeColor: "#0d9488" },
  DISTRIBUTION: { label: "Phân bố", strokeColor: "#0d9488" },
  SITE: { label: "Vị trí", strokeColor: "#0d9488" },
  WITH_SYMPTOM: { label: "Triệu chứng", strokeColor: "#0d9488" },
  HAS_COURSE: { label: "Diễn tiến", strokeColor: "#0284c7" },
  HAS_SYSTEMIC_FINDING: { label: "Toàn thân", strokeColor: "#d97706" },
  HAS_CLINICAL_SIGN: { label: "Dấu hiệu", strokeColor: "#0284c7" },
  HAS_TRIGGER: { label: "Phơi nhiễm", strokeColor: "#d97706" },
  EXPOSURE: { label: "Tác nhân", strokeColor: "#d97706" },
  RESULTS_IN: { label: "Dẫn đến", strokeColor: "#d97706" },
  DIAGNOSED_AS: { label: "Chẩn đoán", strokeColor: "#e11d48" },
  TAKES_DRUG: { label: "Thuốc", strokeColor: "#059669" },
  ALLERGIC_TO: { label: "Dị ứng", strokeColor: "#e11d48" },
  HAS_HISTORY: { label: "Tiền sử", strokeColor: "#0284c7" },
  IN_AGE_GROUP: { label: "Nhóm tuổi", strokeColor: "#0284c7" },
};

export const JOURNEY_SOURCE_LABEL: Record<string, string> = {
  chat: "Tin nhắn", visit: "Lần khám", profile: "Hồ sơ",
};

export function parseJourneySource(source: string) {
  const match = /^(chat|visit|profile):([^:]+):(.*):(\d{4}-\d{2}-\d{2}T.*)$/.exec(source);
  return match ? { kind: match[1], by: match[2], ref: match[3], at: match[4] } : null;
}
