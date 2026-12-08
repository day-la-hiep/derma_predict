"use client";

import { CitationButton, type CitationRef } from "@/features/citation";
import type { DiagnosisSource } from "../types";

// LLM ghi nguồn dạng [E1] hoặc [E1, E2]; backend đã bỏ id không có trong sources
const CITE = /\[(E\d+(?:\s*,\s*E\d+)*)\]/g;

export function toCitation(source: DiagnosisSource | undefined): CitationRef | null {
  if (!source?.document_id) return null;
  return { documentId: source.document_id, chunkId: source.chunk_id, pageStart: source.page_start, pageEnd: source.page_end };
}

export function CitedText({ text, sources }: { text: string; sources: DiagnosisSource[] }) {
  const parts = text.split(CITE);
  // split với nhóm bắt: phần lẻ là danh sách id, phần chẵn là chữ thường
  return (
    <>
      {parts.map((part, i) => {
        if (i % 2 === 0) return part;
        const ids = part.split(",").map((id) => id.trim());
        return (
          <span key={i} className="whitespace-nowrap text-[11px]">
            [
            {ids.map((id, j) => (
              <span key={id}>
                {j > 0 && ", "}
                <CitationButton label={id} citation={toCitation(sources.find((s) => s.id === id))} />
              </span>
            ))}
            ]
          </span>
        );
      })}
    </>
  );
}
