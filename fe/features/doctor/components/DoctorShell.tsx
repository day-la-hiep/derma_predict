"use client";

import { ClipboardList, ListOrdered, Microscope, Stethoscope } from "lucide-react";
import { AppShell, type ShellNavItem } from "@/components/layout/app-shell";
import { doctorPaths } from "../routes";
import { LookupPanel } from "./LookupPanel";

const NAV: ShellNavItem[] = [
  { href: doctorPaths.queue, label: "Khám bệnh trong ca", hint: "Bệnh nhân đã check-in trong ca, xếp theo giờ check-in", icon: ListOrdered },
  { href: doctorPaths.home, label: "Ca khám", hint: "Lịch khám, hồ sơ nhận định và trao đổi với bệnh nhân sau khám", icon: ClipboardList, exact: true },
  { href: doctorPaths.diagnosis, label: "Chẩn đoán", hint: "Nhập dữ kiện lâm sàng, tiền sử, xét nghiệm để nhận gợi ý bệnh phù hợp từ tài liệu", icon: Microscope },
];

export function DoctorShell({ children }: { children: React.ReactNode }) {
  return (
    <AppShell sidebar brandLabel="Bác sĩ" brandIcon={Stethoscope} navTitle="Khu bác sĩ" nav={NAV}>
      {children}
      <LookupPanel />
    </AppShell>
  );
}
