import type { Metadata } from "next";
import { ReceptionShell } from "@/features/appointments/components/ReceptionShell";

export const metadata: Metadata = {
  title: "Khu lễ tân | Derma AI",
  description: "Check-in bệnh nhân đến khám theo lịch đã xác nhận",
};

export default function ReceptionLayout({ children }: { children: React.ReactNode }) {
  return <ReceptionShell>{children}</ReceptionShell>;
}
