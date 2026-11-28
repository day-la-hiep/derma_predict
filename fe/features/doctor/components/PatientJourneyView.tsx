"use client";

import { useState } from "react";
import { GitCommitHorizontal, Info, Network, RotateCw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn, formatDateTime } from "@/lib/utils";
import { errorMessage } from "../api";
import { JOURNEY_EDGE_CONFIG, JOURNEY_NODE_CONFIG, JOURNEY_SOURCE_LABEL, parseJourneySource } from "../constants";
import { usePatientJourneyGraph } from "../hooks";
import type { PatientJourneyNode } from "../types";
import { PatientJourneyCanvas } from "./PatientJourneyCanvas";
import { PatientJourneyTimeline } from "./PatientJourneyTimeline";

const STATUS_LABELS: Record<string, string> = {
  current: "Hiện hành", resolved: "Đã hết", superseded: "Đã thay", confirmed: "Đã xác nhận",
};
const PART_LABELS: Record<string, string> = { "06": "Sáng", "11": "Trưa", "13": "Chiều", "18": "Tối", "21": "Đêm" };

/** Khởi phát theo độ chính xác backend ghi: ngày / buổi / giờ. Đọc thẳng giờ địa phương trong chuỗi ISO, không đổi múi giờ. */
function formatOnset(at: unknown, precision: unknown): string | null {
  if (typeof at !== "string" || !at) return null;
  const day = `${at.slice(8, 10)}/${at.slice(5, 7)}/${at.slice(0, 4)}`;
  if (precision === "part") return `${PART_LABELS[at.slice(11, 13)] ?? at.slice(11, 16)} ${day}`;
  if (precision === "hour") return `${at.slice(11, 16)} ${day}`;
  return day;
}

const FILTERS = [
  { id: "all", label: "Tất cả" },
  { id: "LESION", label: "Tổn thương" },
  { id: "WITH_SYMPTOM", label: "Triệu chứng" },
  { id: "HAS_SYSTEMIC_FINDING", label: "Toàn thân" },
  { id: "DIAGNOSED_AS", label: "Chẩn đoán" },
  { id: "TAKES_DRUG", label: "Thuốc" },
  { id: "ALLERGIC_TO", label: "Dị ứng" },
];

export function PatientJourneyView({ patientId }: { patientId: string }) {
  const [viewMode, setViewMode] = useState<"graph" | "timeline">("graph");
  const [activeFilter, setActiveFilter] = useState("all");
  const [selectedNode, setSelectedNode] = useState<PatientJourneyNode | null>(null);
  const { data: graph, isLoading, isError, error, refetch } = usePatientJourneyGraph(patientId);
  const edges = graph?.edges.filter((edge) =>
    (edge.source === selectedNode?.id || edge.target === selectedNode?.id) && edge.properties.sources?.length,
  ) ?? [];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          {FILTERS.filter((filter) => filter.id === "all" || graph?.edges.some((edge) => edge.type === filter.id)).map((filter) => (
            <Button key={filter.id} variant={activeFilter === filter.id ? "secondary" : "ghost"} size="sm"
              onClick={() => { setActiveFilter(filter.id); setSelectedNode(null); }} aria-pressed={activeFilter === filter.id}>
              {filter.label}
            </Button>
          ))}
        </div>
        <div className="flex items-center gap-1">
          <Button variant={viewMode === "graph" ? "secondary" : "ghost"} size="sm"
            onClick={() => setViewMode("graph")} aria-pressed={viewMode === "graph"}>
            <Network className="size-3.5" /> Đồ thị
          </Button>
          <Button variant={viewMode === "timeline" ? "secondary" : "ghost"} size="sm"
            onClick={() => setViewMode("timeline")} aria-pressed={viewMode === "timeline"}>
            <GitCommitHorizontal className="size-3.5" /> Dòng thời gian
          </Button>
          <Button variant="ghost" size="icon-sm" onClick={() => { setSelectedNode(null); setActiveFilter("all"); void refetch(); }} aria-label="Làm mới">
            <RotateCw className="size-4" />
          </Button>
        </div>
      </div>

      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {isLoading ? (
          <div className="grid flex-1 place-items-center p-8"><Skeleton className="h-64 w-full max-w-md rounded-xl" /></div>
        ) : isError ? (
          <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-2 p-8 text-center">
            <Info className="size-7 text-destructive" />
            <p className="text-sm font-medium">Không tải được đồ thị bệnh nhân</p>
            <p className="text-xs text-muted-foreground">{error ? errorMessage(error) : "Vui lòng thử lại."}</p>
          </div>
        ) : !graph?.edges.length ? (
          <p className="m-auto p-8 text-sm text-muted-foreground">Chưa có dữ kiện trên đồ thị.</p>
        ) : (
          <>
            <div className="relative min-w-0 flex-1">
              {viewMode === "graph" ? (
                <PatientJourneyCanvas graph={graph} selectedNodeId={selectedNode?.id ?? null} onSelectNode={setSelectedNode} activeFilter={activeFilter} />
              ) : (
                <PatientJourneyTimeline graph={graph} selectedNodeId={selectedNode?.id ?? null} onSelectNode={setSelectedNode} activeFilter={activeFilter} />
              )}
            </div>
            {selectedNode && (
              <aside className="absolute inset-y-0 right-0 z-10 w-full overflow-auto border-l bg-card p-4 sm:w-72 md:relative">
                <div className="mb-4 flex items-start justify-between gap-2">
                  <div>
                    <p className="text-xs text-muted-foreground">{JOURNEY_NODE_CONFIG[selectedNode.label]?.label ?? "Khái niệm graph"}</p>
                    <h4 className="font-semibold">{selectedNode.name}</h4>
                    {formatOnset(selectedNode.properties?.onset_at, selectedNode.properties?.onset_precision) && (
                      <p className="text-xs text-muted-foreground">
                        Khởi phát: {formatOnset(selectedNode.properties?.onset_at, selectedNode.properties?.onset_precision)}
                      </p>
                    )}
                  </div>
                  <Button variant="ghost" size="icon-xs" onClick={() => setSelectedNode(null)} aria-label="Đóng chi tiết">
                    <X className="size-4" />
                  </Button>
                </div>
                <ul className="space-y-4">
                  {edges.map((edge, index) => (
                    <li key={edge.id ?? index} className="border-t pt-3 text-sm">
                      <p className="font-medium">{JOURNEY_EDGE_CONFIG[edge.type]?.label ?? edge.type}</p>
                      <p className={cn(edge.properties.polarity === "absent" && "text-muted-foreground")}>
                        {edge.properties.polarity === "absent" ? "Không có " : ""}{edge.properties.text}
                      </p>
                      {edge.properties.detail && <p className="text-muted-foreground">{edge.properties.detail}</p>}
                      {formatOnset(edge.properties.onset_at, edge.properties.onset_precision) && (
                        <p className="text-muted-foreground">Bắt đầu: {formatOnset(edge.properties.onset_at, edge.properties.onset_precision)}</p>
                      )}
                      <p className="mt-1 text-xs text-muted-foreground">
                        {STATUS_LABELS[edge.properties.status]}
                        {edge.properties.confirmed_by_doctor && edge.properties.status !== "confirmed" && " · Bác sĩ xác nhận"}
                      </p>
                      <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
                        {(edge.properties.sources as string[]).map((value) => {
                          const source = parseJourneySource(value);
                          return source && <li key={value}>{JOURNEY_SOURCE_LABEL[source.kind]} · {formatDateTime(source.at)}</li>;
                        })}
                      </ul>
                    </li>
                  ))}
                </ul>
              </aside>
            )}
          </>
        )}
      </div>
    </div>
  );
}
