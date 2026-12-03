"use client";

import { CalendarCheck, ConciergeBell } from "lucide-react";
import { AppShell, type ShellNavItem } from "@/components/layout/app-shell";

const NAV: ShellNavItem[] = [{ href: "/reception", label: "Lịch hôm nay", hint: "Check-in bệnh nhân đến khám", icon: CalendarCheck, exact: true }];

export function ReceptionShell({ children }: { children: React.ReactNode }) {
  return (
    <AppShell brandLabel="Lễ tân" brandIcon={ConciergeBell} navTitle="Khu lễ tân" nav={NAV}>
      {children}
    </AppShell>
  );
}
