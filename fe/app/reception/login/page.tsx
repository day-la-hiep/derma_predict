import type { Metadata } from "next";
import { LoginPage } from "@/features/auth/components/LoginPage";

export const metadata: Metadata = { title: "Đăng nhập lễ tân | Derma AI" };

export default function ReceptionLoginRoute() {
  return <LoginPage area="reception" />;
}
