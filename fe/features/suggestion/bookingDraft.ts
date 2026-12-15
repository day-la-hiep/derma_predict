import { create } from "zustand";

// Điều người bệnh đã nhập ở popup gợi ý, điền sẵn sang màn đặt lịch; không mang theo tên bệnh
interface BookingDraft {
  description: string;
  photos: File[];
  setDraft: (description: string, photos: File[]) => void;
  clearDraft: () => void;
}

export const useBookingDraft = create<BookingDraft>((set) => ({
  description: "",
  photos: [],
  setDraft: (description, photos) => set({ description, photos }),
  clearDraft: () => set({ description: "", photos: [] }),
}));
