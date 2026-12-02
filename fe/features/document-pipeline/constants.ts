import { Database, FileText, Layers, ListTree, type LucideIcon } from "lucide-react";
import type { StageState, StepId } from "./types";

export const STEP_ORDER: StepId[] = ["ingest", "toc", "chunks", "index"];

export const STEP_INFO: Record<StepId, { label: string; icon: LucideIcon; desc: string; review: string; note?: string }> = {
  ingest: {
    label: "Đọc nội dung",
    icon: FileText,
    desc: "Chuyển file PDF thành văn bản theo từng trang để hệ thống làm việc được với nội dung sách. Sách scan hoặc có chữ bị lỗi sẽ được nhận dạng từ ảnh trang (mất nhiều thời gian hơn). Có thể dừng và tiếp tục sau.",
    note: "Bước Mục lục cần nội dung đã đọc để tìm dòng tiêu đề của từng mục trong outline.",
    review: "Mở vài trang ở khung bên phải để kiểm tra văn bản có được đọc đúng không. Trang không cần dùng (vd phần chỉ mục cuối sách) có thể loại trong Cài đặt.",
  },
  toc: {
    label: "Mục lục",
    icon: ListTree,
    desc: "Dựng cây mục nhiều cấp của sách từ file outline (soạn sẵn, upload khi chạy bước): mỗi mục ghi cấp, tiêu đề và trang PDF chứa tiêu đề. Hệ thống tìm đúng dòng tiêu đề của từng mục trong nội dung đã đọc để biết mục bắt đầu ở đâu.",
    review: "Kiểm tra các mục “chưa định vị”: sửa tiêu đề cho khớp chữ trong sách hoặc sửa số trang trong file outline, rồi chạy lại bước với file mới.",
  },
  chunks: {
    label: "Chia đoạn",
    icon: Layers,
    desc: "Chia nội dung thành các đoạn ngắn theo đúng cấu trúc mục lục: mỗi đoạn chỉ thuộc một mục, không lẫn sang bệnh hay bài khác. Mỗi đoạn ghi rõ đường dẫn các cấp mục lục và số trang nguồn để tra cứu, trích dẫn.",
    review: "Xem các đoạn theo cây mục lục, kiểm tra đoạn có đúng mục và đúng trang không. Đoạn quá ngắn/dài hoặc có vị trí chưa chắc chắn được đánh dấu “cần xem”.",
  },
  index: {
    label: "Kho tri thức",
    icon: Database,
    desc: "Lưu các đoạn nội dung vào kho tri thức của trợ lý AI để có thể tra cứu theo ý nghĩa. Mỗi đoạn được lưu kèm đường dẫn mục lục, số trang và vị trí file PDF gốc. Làm lại bước này sẽ thay thế toàn bộ đoạn cũ của sách.",
    note: "Nếu sau này sửa mục lục hoặc chia đoạn lại, hãy làm lại bước này để kho tri thức khớp nội dung mới nhất.",
    review: "Kiểm tra số đoạn đã lưu khớp với số đoạn ở bước Chia đoạn. Sau khi xác nhận, nội dung sách sẵn sàng cho trợ lý AI sử dụng.",
  },
};


export const LEVELS = [
  // level 0-3 của backend hiển thị thành cấp 1-4 (cấp 1 là cấp lớn nhất)
  { v: 0, label: "Cấp 1" },
  { v: 1, label: "Cấp 2" },
  { v: 2, label: "Cấp 3" },
  { v: 3, label: "Cấp 4" },
];
export const LEVEL_TONE = ["text-violet-600 dark:text-violet-400", "text-brand", "text-foreground", "text-muted-foreground"];

export const STATE_INFO: Record<StageState, { label: string; tone: string }> = {
  not_started: { label: "Chưa bắt đầu", tone: "bg-muted text-muted-foreground border-border" },
  running: { label: "Đang xử lý", tone: "bg-brand/10 text-brand border-brand/30" },
  pending_review: {
    label: "Chờ xác nhận",
    tone: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/30",
  },
  approved: {
    label: "Đã xác nhận",
    tone: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
  },
  failed: { label: "Lỗi", tone: "bg-destructive/10 text-destructive border-destructive/30" },
  cancelled: { label: "Đã dừng", tone: "bg-muted text-muted-foreground border-border" },
  stale: {
    label: "Cần làm lại",
    tone: "bg-orange-500/10 text-orange-600 dark:text-orange-400 border-orange-500/30",
  },
};
