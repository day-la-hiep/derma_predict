"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

interface ActiveProfileState {
  activeProfileId: string | null;
  setActiveProfileId: (id: string | null) => void;
}

// Chỉ là lựa chọn UI (hồ sơ đang xem ở màn hồ sơ / đặt lịch; chat không dùng); danh sách hồ sơ lấy từ server qua `hooks.ts`
export const useActiveProfileStore = create<ActiveProfileState>()(
  persist(
    (set) => ({
      activeProfileId: null,
      setActiveProfileId: (activeProfileId) => set({ activeProfileId }),
    }),
    { name: "derma-active-profile" }
  )
);
