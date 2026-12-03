"use client";

import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useActiveProfile } from "@/features/patient-profile/hooks";
import { BookingPanel } from "./BookingPanel";

// Màn đặt lịch trong khu vực nội dung chính (sidebar chat vẫn giữ bên trái); danh sách lượt khám nằm ở màn Hồ sơ
export function AppointmentsView({ onBack, onBooked }: { onBack: () => void; onBooked: () => void }) {
  const { activeProfile } = useActiveProfile();

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col bg-background">
      <header className="flex shrink-0 items-center gap-3 border-b border-border/80 bg-background/80 px-4 py-3 backdrop-blur-md">
        <Button
          variant="ghost"
          size="iconSm"
          onClick={onBack}
          aria-label="Quay lại chat"
          className="rounded-lg text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-4" />
        </Button>
        <h1 className="font-serif text-sm font-semibold tracking-tight text-foreground">Đặt lịch khám</h1>
        {activeProfile && <span className="truncate text-xs text-muted-foreground">· {activeProfile.full_name}</span>}
      </header>

      <div className="mx-auto flex w-full min-h-0 max-w-4xl flex-1 flex-col gap-5 overflow-y-auto p-6">
        {activeProfile ? (
          <BookingPanel key={activeProfile.id} profile={activeProfile} onCancel={onBack} onBooked={onBooked} />
        ) : (
          <p className="text-xs text-muted-foreground">Đang tải hồ sơ…</p>
        )}
      </div>
    </div>
  );
}
