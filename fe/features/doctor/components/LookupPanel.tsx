"use client";

import { useEffect, useRef, useState } from "react";
import { BookOpenText, Plus, SendHorizontal, Sparkles, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { Hint } from "@/components/ui/hint";
import { MessageBubble } from "@/features/chat/components/MessageBubble";
import { MarkdownMessage } from "@/features/chat/components/MarkdownMessage";
import { useChatStore } from "@/features/chat/store";
import type { ChatMessage } from "@/features/chat/types";
import { CitationButton, type CitationRef } from "@/features/citation";

const SOURCE_LINK = /\[(E\d+) · [^\n]*?\]\((#cite\/[^)\s]+)\)/g;

function parseCitation(href: string): CitationRef | null {
  const [documentId, chunkId, start, end] = href.replace("#cite/", "").split("/").map(decodeURIComponent);
  if (!documentId || !start) return null;
  return { documentId, chunkId: chunkId || null, pageStart: Number(start), pageEnd: Number(end) || null };
}

function Answer({ message }: { message: ChatMessage }) {
  if (!message.content) {
    return message.status === "streaming" ? (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Sparkles className="size-4 animate-spin text-brand" /> Đang tra cứu...
      </p>
    ) : (
      <p className="text-sm text-muted-foreground">Đã dừng.</p>
    );
  }
  // danh sách nguồn ở cuối mang vị trí của từng mã, dùng lại để mã [E#] giữa câu cũng bấm được
  const targets = new Map(Array.from(message.content.matchAll(SOURCE_LINK), (m) => [m[1], m[2]]));
  const content = message.content.replace(/\[(E\d+(?:\s*,\s*E\d+)*)\]/g, (whole, ids: string) =>
    ids.split(",").map((raw) => {
      const id = raw.trim();
      return targets.has(id) ? `[${id}](${targets.get(id)})` : `[${id}]`;
    }).join(" "),
  );
  return (
    <div className="text-sm leading-relaxed">
      <MarkdownMessage
        content={content}
        components={{
          a: ({ href, children }) => {
            const citation = href?.startsWith("#cite/") ? parseCitation(href) : null;
            if (!citation) return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
            return <CitationButton pdfInTab label={String(children)} citation={citation} />;
          },
        }}
      />
    </div>
  );
}

export function LookupPanel() {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const messages = useChatStore((s) => (s.activeId ? s.messagesByConversation[s.activeId] : undefined));
  const streaming = useChatStore((s) => (s.activeId ? s.hasActiveStream(s.activeId) : false));

  const openPanel = async () => {
    setOpen(true);
    const store = useChatStore.getState();
    if (store.initialized) return;
    await store.init();
    // mở lại lần tra gần nhất, vì panel không có danh sách hội thoại
    const latest = useChatStore.getState().conversations[0];
    if (latest) await useChatStore.getState().selectConversation(latest.id);
  };

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages, open]);

  const send = () => {
    if (!draft.trim() || streaming) return;
    useChatStore.getState().sendMessage(draft);
    setDraft("");
  };

  return (
    <>
      <Button variant="brand" className="fixed right-6 bottom-8 z-40 rounded-full print:hidden" onClick={() => void openPanel()}>
        <BookOpenText /> Tra cứu
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="right" aria-describedby={undefined} className="w-full gap-0 p-0 sm:max-w-md"
          onOpenAutoFocus={(e) => {
            e.preventDefault();
            inputRef.current?.focus();
          }}
        >
          <div className="flex h-14 shrink-0 items-center gap-2 border-b border-border pr-12 pl-4">
            <SheetTitle className="flex-1 text-sm">Tra cứu nhanh</SheetTitle>
            <Hint content="Bắt đầu một lần tra cứu mới. Các câu đã hỏi vẫn được lưu.">
              <Button variant="outline" size="sm" disabled={streaming} onClick={() => useChatStore.getState().startNewChat()}>
                <Plus /> Mới
              </Button>
            </Hint>
          </div>
          <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
            {messages?.length ? (
              messages.map((message) =>
                message.role === "user" ? <MessageBubble key={message.id} message={message} /> : <Answer key={message.id} message={message} />,
              )
            ) : (
              <p className="m-auto max-w-64 text-center text-sm text-muted-foreground">
                Hỏi một câu kiến thức da liễu. Câu trả lời lấy từ giáo trình, kèm nguồn.
              </p>
            )}
            <div ref={bottomRef} />
          </div>
          <form
            className="flex items-end gap-2 border-t border-border p-3"
            onSubmit={(e) => {
              e.preventDefault();
              send();
            }}
          >
            <Textarea
              ref={inputRef}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  send();
                }
              }}
              placeholder="Nhập câu hỏi"
              rows={2}
              className="min-h-10 flex-1 resize-none text-sm"
            />
            {streaming ? (
              <Button
                type="button"
                variant="outline"
                size="icon"
                aria-label="Dừng"
                onClick={() => {
                  const { activeId, stopTurn } = useChatStore.getState();
                  if (activeId) void stopTurn(activeId);
                }}
              >
                <Square className="fill-current" />
              </Button>
            ) : (
              <Button type="submit" variant="brand" size="icon" aria-label="Gửi" disabled={!draft.trim()}>
                <SendHorizontal />
              </Button>
            )}
          </form>
        </SheetContent>
      </Sheet>
    </>
  );
}
