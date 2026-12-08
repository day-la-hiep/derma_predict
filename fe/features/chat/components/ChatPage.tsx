"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useChatStore } from "../store";
import { chatPaths, parseChatRoute } from "../routes";
import { ChatSidebar } from "./ChatSidebar";
import { ChatHeader } from "./ChatHeader";
import { MessageList } from "./MessageList";
import { ChatInput } from "./ChatInput";
import { AppointmentsView } from "@/features/appointments";
import { ProfileView } from "@/features/patient-profile/components/ProfileView";
import { SidebarProvider } from "@/components/ui/sidebar";

export function ChatPage() {
  const router = useRouter();
  const routeKey = usePathname();
  const route = parseChatRoute(routeKey);
  const view = route.kind === "profiles" ? "profile" : route.kind === "appointments" ? "appointments" : "chat";

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  const activeId = useChatStore((s) => s.activeId);
  const initialized = useChatStore((s) => s.initialized);
  const messages = useChatStore(
    (s) => (activeId ? s.messagesByConversation[activeId] : undefined)
  );
  const loadingMessages = useChatStore((s) => s.loadingMessages);
  const selectConversation = useChatStore((s) => s.selectConversation);
  const startNewChat = useChatStore((s) => s.startNewChat);

  // /chats chỉ là cổng vào: chuyển sang trang hội thoại mới
  useEffect(() => {
    if (route.kind === "entry") router.replace(chatPaths.new);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ chạy lại khi đổi route
  }, [routeKey]);

  // URL -> store: mở đúng hội thoại / trạng thái "mới"
  useEffect(() => {
    if (!initialized) return;
    const state = useChatStore.getState();
    if (route.kind === "new") {
      if (state.activeId !== null) startNewChat();
      return;
    }
    if (route.kind !== "conversation") return;
    const conversation = state.conversations.find((c) => c.id === route.id);
    if (!conversation) {
      // id không còn / không thuộc tài khoản này: về cổng vào để chọn lại
      router.replace(chatPaths.entry);
      return;
    }
    if (state.activeId !== route.id) void selectConversation(route.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ chạy lại khi đổi route / dữ liệu nền sẵn sàng
  }, [routeKey, initialized]);

  // store -> URL: gửi tin đầu tiên ở "hội thoại mới" tạo record thật (activeId từ rỗng thành có), thay /chats/new bằng /chats/<id> (không thêm lịch sử)
  const prevActiveId = useRef(activeId);
  useEffect(() => {
    const was = prevActiveId.current;
    prevActiveId.current = activeId;
    if (route.kind === "new" && was === null && activeId) router.replace(chatPaths.conversation(activeId));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ phản ứng khi activeId đổi
  }, [activeId]);

  // đang mở hội thoại theo URL mà store chưa chuyển sang (lần tải đầu, hoặc vừa bấm): chưa vẽ nội dung cũ
  const syncing = route.kind === "entry" || (route.kind === "conversation" && activeId !== route.id);

  return (
    <SidebarProvider open={!sidebarCollapsed} onOpenChange={(open) => setSidebarCollapsed(!open)} className="min-h-dvh flex-row">
      <div className="flex h-dvh w-full overflow-hidden bg-background">
        <ChatSidebar
          open={sidebarOpen}
          collapsed={sidebarCollapsed}
          activeView={view}
          onClose={() => setSidebarOpen(false)}
          onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
          onOpenProfile={() => {
            router.push(chatPaths.profiles);
            setSidebarOpen(false);
          }}
          onOpenAppointments={() => {
            router.push(chatPaths.appointments);
            setSidebarOpen(false);
          }}
          onNewChat={() => router.push(chatPaths.new)}
          onSelectConversation={(id) => router.push(chatPaths.conversation(id))}
        />

        <div className="flex min-w-0 flex-1 flex-col bg-background">
          {view === "profile" ? (
            <ProfileView
              onBack={() => router.push(chatPaths.entry)}
              onBook={() => router.push(chatPaths.appointments)}
            />
          ) : view === "appointments" ? (
            <AppointmentsView onBack={() => router.push(chatPaths.entry)} onBooked={() => router.push(chatPaths.profiles)} />
          ) : syncing ? (
            <div className="flex-1" aria-busy="true" />
          ) : (
            <>
              <ChatHeader onOpenSidebar={() => setSidebarOpen(true)} />
              <main className="flex flex-1 flex-col overflow-hidden bg-background">
                <div className="flex flex-1 flex-col overflow-y-auto bg-background">
                  <MessageList
                    conversationId={activeId ?? ""}
                    messages={messages ?? []}
                    loading={loadingMessages}
                  />
                </div>
                <div className="relative bg-background">
                  <ChatInput
                    conversationId={activeId ?? undefined}
                    onOpenSidebar={() => setSidebarOpen(true)}
                  />
                </div>
              </main>
            </>
          )}
        </div>
      </div>
    </SidebarProvider>
  );
}
