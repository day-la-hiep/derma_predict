"use client";

import { useMemo } from "react";
import { Calendar } from "lucide-react";
import { cn, formatDateTime } from "@/lib/utils";
import { JOURNEY_EDGE_CONFIG, JOURNEY_SOURCE_LABEL, parseJourneySource } from "../constants";
import type { PatientJourneyEdge, PatientJourneyGraph, PatientJourneyNode } from "../types";

interface PatientJourneyTimelineProps {
  graph: PatientJourneyGraph;
  selectedNodeId: string | null;
  onSelectNode: (node: PatientJourneyNode | null) => void;
  activeFilter: string;
}

export function PatientJourneyTimeline({ graph, selectedNodeId, onSelectNode, activeFilter }: PatientJourneyTimelineProps) {
  const groups = useMemo(() => {
    const byId = new Map(graph.nodes.map((node) => [node.id, node]));
    const bySource = new Map<string, { kind: string; at: string; entries: { edge: PatientJourneyEdge; node: PatientJourneyNode }[] }>();
    for (const edge of graph.edges) {
      const node = byId.get(edge.target);
      if (!node || (activeFilter !== "all" && edge.type !== activeFilter)) continue;
      for (const value of (edge.properties.sources ?? []) as string[]) {
        const source = parseJourneySource(value);
        if (!source) continue;
        const key = `${source.kind}:${source.ref || source.at}`;
        const group = bySource.get(key) ?? { kind: source.kind, at: source.at, entries: [] };
        if (!group.entries.some((entry) => entry.edge === edge)) group.entries.push({ edge, node });
        bySource.set(key, group);
      }
    }
    return [...bySource.entries()].sort(([, a], [, b]) => Date.parse(b.at) - Date.parse(a.at));
  }, [graph, activeFilter]);

  if (!groups.length) {
    return (
      <div className="flex h-64 flex-col items-center justify-center p-6 text-muted-foreground">
        <Calendar className="mb-2 size-8 opacity-30" />
        <p className="text-sm">Chưa có dữ kiện có nguồn thời gian.</p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto px-6 py-5">
      <ol className="space-y-6 border-l border-border pl-5">
        {groups.map(([key, group]) => (
          <li key={key} className="relative">
            <span className="absolute -left-6 top-1.5 size-2 rounded-full bg-brand" />
            <p className="text-xs text-muted-foreground">{JOURNEY_SOURCE_LABEL[group.kind]} · {formatDateTime(group.at)}</p>
            <ul className="mt-2 space-y-1">
              {group.entries.map(({ edge, node }, index) => (
                <li key={edge.id ?? index} className="text-sm">
                  <button type="button" onClick={() => onSelectNode(selectedNodeId === node.id ? null : node)}
                    className={cn("text-left hover:underline", selectedNodeId === node.id && "font-semibold text-brand")}>
                    <span className="text-muted-foreground">{JOURNEY_EDGE_CONFIG[edge.type]?.label ?? edge.type} · </span>
                    {edge.properties.polarity === "absent" ? "Không có " : ""}{edge.properties.text || node.name}
                  </button>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  );
}
