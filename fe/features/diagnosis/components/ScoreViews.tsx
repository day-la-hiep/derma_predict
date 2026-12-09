"use client";

import { Hint } from "@/components/ui/hint";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { IMAGE_MODEL_OPTIONS } from "@/features/chat/constants";
import type { DiagnosisResult } from "../api";
import type { DiagnosisCandidate } from "../types";

export function CnnModelSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-muted-foreground">
      Mô hình CNN cho ảnh
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger size="sm" className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>
          {IMAGE_MODEL_OPTIONS.map((option) => (
            <SelectItem key={option.id} value={option.id}>{option.label} · {option.description}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </label>
  );
}

const ROLE_LABELS: Record<string, string> = {
  LESION: "thương tổn", COLOR: "màu", FEATURE: "đặc điểm", CONFIGURATION: "hình dạng", DISTRIBUTION: "phân bố", SITE: "vị trí",
  WITH_SYMPTOM: "triệu chứng", HISTORY: "tiền sử", DRUG: "thuốc", EXPOSURE: "phơi nhiễm", TEST_FINDING: "xét nghiệm",
};

// điểm tổng = điểm tri thức + điểm ảnh; hai phần cùng đơn vị log-ratio so với đoán ngẫu nhiên nên cộng được
export function ScoreBreakdown({ c, hasImages }: { c: DiagnosisCandidate; hasImages: boolean }) {
  const parts = c.score_parts ?? [];
  return (
    <div className="grid grid-cols-3 gap-2 rounded-lg border border-border bg-card p-2 text-xs">
      <Hint content="Điểm tri thức + điểm ảnh, dùng để xếp hạng. Không phải xác suất mắc bệnh.">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Điểm tổng</p>
          <p className="font-mono text-base font-semibold tabular-nums text-foreground">{c.score.toFixed(2)}</p>
        </div>
      </Hint>
      <Hint content="Tổng IDF ln((D+1)/(df+1)) của dữ kiện khớp graph, trừ IDF của dữ kiện trái tài liệu, cộng/trừ xét nghiệm.">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Điểm tri thức</p>
          <p className="font-mono text-base font-semibold tabular-nums text-foreground">{(c.graph_score ?? c.score).toFixed(2)}</p>
        </div>
      </Hint>
      <Hint content="ln(p·K): p là softmax CNN của nhãn ứng với bệnh (cao nhất qua các ảnh, nhãn có thể là nhóm bệnh), K là số lớp. Bằng 0 khi CNN đoán ngang ngẫu nhiên hoặc không có lớp cho bệnh.">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Điểm ảnh</p>
          {c.cnn ? (
            <p><span className="font-mono text-base font-semibold tabular-nums text-foreground">{c.cnn.weight >= 0 ? "+" : ""}{c.cnn.weight.toFixed(2)}</span> <span className="text-muted-foreground">{c.cnn.label} · {(c.cnn.confidence * 100).toFixed(1)}%</span></p>
          ) : (
            <p className="pt-1 text-muted-foreground">{hasImages ? "CNN không có lớp này" : "Chưa có ảnh"}</p>
          )}
        </div>
      </Hint>
      {parts.length > 0 && (
        <ul className="col-span-3 flex flex-col gap-0.5 border-t border-border pt-1.5">
          {parts.map((part) => (
            <li key={`${part.role}-${part.name}`} className="flex justify-between gap-2">
              <div className="min-w-0 text-foreground">{part.name} <span className="text-muted-foreground">({ROLE_LABELS[part.role] ?? part.role})</span>
                {part.evidence && <details className="mt-1 text-muted-foreground"><summary className="cursor-pointer">Nguồn · {part.evidence.title}, tr. {part.evidence.original_page}</summary><blockquote className="mt-1 border-l border-border pl-2">{part.evidence.quote}</blockquote></details>}
              </div>
              <span className="font-mono tabular-nums text-muted-foreground">{part.weight >= 0 ? "+" : ""}{part.weight.toFixed(2)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// Mỗi cách tính một danh sách riêng để bác sĩ thấy graph và CNN xếp bệnh khác nhau thế nào; danh sách cuối xếp theo điểm tổng
export function MethodRankings({ data }: { data: DiagnosisResult }) {
  const imageScores = new Map<string, { label: string; name: string; confidence: number }>();
  data.imagePredictions?.forEach((prediction) => prediction.top.forEach((item) => {
    const best = imageScores.get(item.disease);
    if (!best || item.confidence > best.confidence) imageScores.set(item.disease, { label: item.disease, name: item.name ?? "", confidence: item.confidence });
  }));
  const imageRanking = [...imageScores.values()].sort((a, b) => b.confidence - a.confidence);
  const graphRanking = data.graph_ranking ?? [];
  if (graphRanking.length === 0 && imageRanking.length === 0) return null;
  return (
    <section className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
      <h2 className="text-sm font-semibold text-foreground">Xếp hạng theo từng cách tính</h2>
      <div className="grid gap-3">
        <div>
          <Hint content="Xếp chỉ theo điểm tri thức (IDF khớp trừ IDF trái tài liệu), tối đa 10 bệnh qua cổng graph.">
            <h3 className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Điểm tri thức</h3>
          </Hint>
          {graphRanking.length === 0 ? <p className="text-xs text-muted-foreground">Chưa có dữ kiện khớp.</p> : (
            <ol className="mt-1 flex flex-col gap-0.5">
              {graphRanking.map((item, i) => (
                <li key={item.disease_id} className="flex justify-between gap-2 text-xs">
                  <span className="text-foreground"><span className="mr-1.5 font-mono text-muted-foreground">{i + 1}</span>{item.name}</span>
                  <span className="font-mono tabular-nums text-muted-foreground">{item.score.toFixed(2)}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
        <div>
          <Hint content="Xếp theo xác suất softmax cao nhất của CNN qua các ảnh. Nhãn CNN có thể là cả một nhóm bệnh; không phải xác suất mắc bệnh.">
            <h3 className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Điểm ảnh</h3>
          </Hint>
          {imageRanking.length === 0 ? <p className="text-xs text-muted-foreground">Chưa có ảnh.</p> : (
            <ol className="mt-1 flex flex-col gap-0.5">
              {imageRanking.map((item, i) => (
                <li key={item.label} className="flex justify-between gap-2 text-xs">
                  <span className="text-foreground"><span className="mr-1.5 font-mono text-muted-foreground">{i + 1}</span>{item.name || item.label} {item.name && <span className="text-muted-foreground">({item.label})</span>}</span>
                  <span className="font-mono tabular-nums text-muted-foreground">{(item.confidence * 100).toFixed(1)}%</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </section>
  );
}
