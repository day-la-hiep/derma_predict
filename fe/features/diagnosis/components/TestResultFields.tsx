"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/services/client";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { TEST_FLAG_LABELS, newTestParameter } from "../constants";
import type { TestFlag, TestParameter, TestRow } from "../types";

type Suggestion = { result: string; when: string };

export function TestResultFields({ value, onChange }: { value: TestRow; onChange: (patch: Partial<TestRow>) => void }) {
  const [customTest, setCustomTest] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["vocabulary", "test-results", value.name],
    queryFn: async () => (await api.get<{ data: Suggestion[] }>("/vocabulary/test-results", { params: { test_id: value.name } })).data.data,
    enabled: !!value.name,
    staleTime: 5 * 60_000,
  });
  const suggestions = query.data ?? [];
  const results = [...new Set(suggestions.map((item) => item.result))];
  const custom = customTest === value.name || (!!value.result && !results.includes(value.result));
  const selected = !custom && results.includes(value.result) ? value.result : "";
  return <div className="space-y-3">
    <label className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground">Kết luận xét nghiệm
      <select aria-label="Kết luận xét nghiệm" className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground" value={custom ? "__other" : selected} onChange={(event) => { setCustomTest(event.target.value === "__other" ? value.name : null); onChange({ result: event.target.value === "__other" ? "" : event.target.value, findings: [] }); }}>
        <option value="">Chọn kết quả</option>
        {results.map((result) => <option key={result} value={result}>{result}</option>)}
        <option value="__other">Kết quả khác</option>
      </select>
    </label>
    {query.isFetching && <p role="status" className="text-xs text-muted-foreground">Đang tải gợi ý…</p>}
    {query.isError && <p role="alert" className="text-xs text-destructive">Chưa tải được gợi ý. Có thể nhập kết quả khác. <button type="button" className="underline" onClick={() => void query.refetch()}>Thử lại</button></p>}
    {!query.isFetching && !query.isError && value.name && !results.length && <p className="text-xs text-muted-foreground">Chưa có gợi ý cho xét nghiệm này.</p>}
    {custom && <Input aria-label="Kết quả khác" placeholder="Nhập kết quả" value={value.result} onChange={(event) => onChange({ result: event.target.value })} />}
    {selected && suggestions.filter((item) => item.result === selected && item.when).map((item) => <p key={item.when} className="text-xs text-muted-foreground">Điều kiện theo tài liệu: {item.when}</p>)}
    <label className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground">Ghi chú
      <Textarea aria-label="Ghi chú xét nghiệm" placeholder="Bổ sung kết quả" value={value.description} onChange={(event) => onChange({ description: event.target.value })} />
    </label>
  </div>;
}

// xét nghiệm nhiều chỉ số (công thức máu...) nhập từng dòng: tên, giá trị, đơn vị, khoảng tham chiếu, cờ
export function TestParameterRows({ value, onChange }: { value: TestParameter[]; onChange: (v: TestParameter[]) => void }) {
  const set = (index: number, patch: Partial<TestParameter>) => onChange(value.map((p, i) => (i === index ? { ...p, ...patch } : p)));
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-muted-foreground">Chỉ số</span>
        <Button type="button" variant="ghost" size="xs" onClick={() => onChange([...value, newTestParameter()])}><Plus /> Thêm chỉ số</Button>
      </div>
      {value.map((p, i) => (
        <div key={i} className="grid items-center gap-1.5 @lg:grid-cols-[1fr_6rem_5rem_7rem_7rem_auto]">
          <Input value={p.name} onChange={(e) => set(i, { name: e.target.value })} placeholder="Tên chỉ số" aria-label="Tên chỉ số" className="h-8" />
          <Input value={p.value} onChange={(e) => set(i, { value: e.target.value })} placeholder="Giá trị" aria-label="Giá trị" className="h-8 font-mono tabular-nums" />
          <Input value={p.unit} onChange={(e) => set(i, { unit: e.target.value })} placeholder="Đơn vị" aria-label="Đơn vị" className="h-8" />
          <Input value={p.referenceRange} onChange={(e) => set(i, { referenceRange: e.target.value })} placeholder="Tham chiếu" aria-label="Khoảng tham chiếu" className="h-8" />
          <select aria-label="Đánh giá" value={p.flag} onChange={(e) => set(i, { flag: e.target.value as TestFlag })}
            className="h-8 rounded-md border border-input bg-background px-2 text-sm text-foreground">
            {(Object.keys(TEST_FLAG_LABELS) as TestFlag[]).map((flag) => <option key={flag} value={flag}>{TEST_FLAG_LABELS[flag]}</option>)}
          </select>
          <Button type="button" variant="ghost" size="xs" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label="Xoá chỉ số"><Trash2 /></Button>
        </div>
      ))}
    </div>
  );
}
