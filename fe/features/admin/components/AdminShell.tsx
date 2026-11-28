"use client";

import { ListTree, ShieldCheck } from "lucide-react";
import { AppShell, type ShellNavItem } from "@/components/layout/app-shell";

const NAV: ShellNavItem[] = [
  { href: "/admin/documents", label: "Sách giáo khoa", hint: "Số hóa sách, chuẩn bị tri thức cho trợ lý AI", icon: ListTree },
];

export function AdminShell({ children }: { children: React.ReactNode }) {
  return (
    <AppShell brandLabel="Quản trị" brandIcon={ShieldCheck} navTitle="Khu quản trị" nav={NAV} sidebar>
      {children}
    </AppShell>
  );
}
