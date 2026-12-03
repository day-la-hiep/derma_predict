"use client";

import { CalendarCheck, ConciergeBell, Search } from "lucide-react";
import { AppShell, type ShellNavItem } from "@/components/layout/app-shell";

const NAV: ShellNavItem[] = [
  { href: "/reception", label: "Tiếp nhận & check-in", hint: "Đối chiếu lịch hẹn và check-in khách đến khám", icon: CalendarCheck, exact: true },
  { href: "/reception/lookup", label: "Tra cứu lịch hẹn", hint: "Tìm lịch hẹn theo khoảng ngày, bệnh nhân, bác sĩ", icon: Search },
];

export function ReceptionShell({ children }: { children: React.ReactNode }) {
  return (
    <AppShell sidebar brandLabel="Lễ tân" brandIcon={ConciergeBell} navTitle="Khu lễ tân" nav={NAV}>
      {children}
    </AppShell>
  );
}
