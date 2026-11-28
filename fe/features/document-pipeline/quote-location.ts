import type { QueryClient } from "@tanstack/react-query";
import { documentApi } from "./api";
import type { SourcePage } from "./types";

export type QuoteSource = { quote: string; chunkId: string; page: number };
export type QuoteRange = { page: number; start: number; end: number };

export const pageTextKey = (documentId: string, page: number) => ["toc", documentId, "pagetext", page] as const;

function findQuote(pages: SourcePage[], pattern: RegExp): QuoteRange[] {
  const match = pattern.exec(pages.map((page) => page.text).join("\n"));
  if (!match) return [];

  const end = match.index + match[0].length;
  let offset = 0;
  return pages.flatMap((page) => {
    const startInPage = Math.max(0, match.index - offset);
    const endInPage = Math.min(page.text.length, end - offset);
    offset += page.text.length + 1;
    return startInPage < endInPage ? [{ page: page.page, start: startInPage, end: endInPage }] : [];
  });
}

/** Tìm nguyên văn trong OCR, cho phép khoảng trắng khác nhau giữa chunk và trang. */
export async function locateQuote(client: QueryClient, documentId: string, source: QuoteSource, signal: AbortSignal) {
  const words = source.quote.trim().split(/\s+/u);
  const pattern = new RegExp(words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+"), "u");
  const getPage = (page: number) => client.fetchQuery({
    queryKey: pageTextKey(documentId, page),
    queryFn: () => documentApi.page(documentId, page),
    staleTime: 60_000,
  });

  const originalPage = await getPage(source.page);
  const originalMatch = findQuote([originalPage], pattern);
  if (originalMatch.length) return originalMatch;

  signal.throwIfAborted();
  // File chunk được ghi theo seq từ 1. Đối chiếu ID để tránh tra nhầm khi chunk cũ đã thay đổi.
  const sequence = Number(/:c(\d+)$/.exec(source.chunkId)?.[1]);
  if (!sequence) return [];
  const { items } = await documentApi.chunks(documentId, { page: sequence, pageSize: 1 });
  const chunk = items[0];
  if (chunk?.chunk_id !== source.chunkId) return [];

  const pages: SourcePage[] = [];
  for (let page = chunk.page_start; page <= chunk.page_end; page++) {
    signal.throwIfAborted();
    pages.push(page === source.page ? originalPage : await getPage(page));
    const ranges = findQuote(pages, pattern);
    if (ranges.length) return ranges;
  }
  return [];
}
