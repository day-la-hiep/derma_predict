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

// điểm tổng (0–1) = phần tri thức + phần ảnh, mỗi phần tối đa 0,5; chỉ có phần tri thức khi chưa có ảnh
export function ScoreBreakdown({ c, hasImages }: { c: DiagnosisCandidate; hasImages: boolean }) {
  return (
    <div className="grid grid-cols-3 gap-2 rounded-lg border border-border bg-card p-2 text-xs">
      <Hint content="50% điểm tri thức chuẩn hoá (chia cho bệnh cao nhất) + 50% xác suất CNN, dùng để xếp hạng. Chưa có ảnh thì chỉ còn điểm tri thức chuẩn hoá. Không phải xác suất mắc bệnh.">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Điểm tổng</p>
          <p className="font-mono text-base font-semibold tabular-nums text-foreground">{c.score.toFixed(2)}</p>
        </div>
      </Hint>
      <Hint content="Tổng IDF ln((D+1)/(df+1)) của dữ kiện khớp graph, trừ IDF của dữ kiện trái tài liệu, cộng/trừ xét nghiệm.">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Điểm tri thức</p>
          <p className="font-mono text-base font-semibold tabular-nums text-foreground">{(c.graph_score ?? c.score).toFixed(2)}</p>
          {c.graph_weight !== undefined && <p className="text-muted-foreground">góp {c.graph_weight.toFixed(2)} vào điểm tổng</p>}
        </div>
      </Hint>
      <Hint content="Phần của CNN trong điểm tổng: 0,5 × xác suất softmax của nhãn ứng với bệnh (cao nhất qua các ảnh, nhãn có thể là nhóm bệnh). CNN không có lớp cho bệnh thì tính như đoán ngẫu nhiên (1/K).">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Điểm ảnh</p>
          {c.cnn ? (
            <p><span className="font-mono text-base font-semibold tabular-nums text-foreground">+{c.cnn.weight.toFixed(2)}</span> <span className="text-muted-foreground">{c.cnn.label} · {(c.cnn.confidence * 100).toFixed(1)}%</span></p>
          ) : (
            <p className="pt-1 text-muted-foreground">{hasImages ? "CNN không có lớp này" : "Chưa có ảnh"}</p>
          )}
        </div>
      </Hint>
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
