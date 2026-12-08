"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/services/client";
import type { TestRow } from "../types";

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
