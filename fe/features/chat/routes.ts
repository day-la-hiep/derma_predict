export const chatPaths = {
  // cổng vào: luôn mở hội thoại mới (chat không gắn hồ sơ, mỗi hội thoại độc lập)
  entry: "/chats",
  // màn quản lý hồ sơ, không nằm dưới /chats
  profiles: "/profile",
  // màn lịch khám, cùng cấp với hồ sơ
  appointments: "/appointments",
  new: "/chats/new",
  conversation: (id: string) => `/chats/${encodeURIComponent(id)}`,
};

export type ChatRoute =
  | { kind: "entry" }
  | { kind: "profiles" }
  | { kind: "appointments" }
  | { kind: "new" }
  | { kind: "conversation"; id: string };

export function parseChatRoute(pathname: string): ChatRoute {
  const [area, first] = pathname.split("/").filter(Boolean);
  if (area === "profile") return { kind: "profiles" };
  if (area === "appointments") return { kind: "appointments" };
  if (!first) return { kind: "entry" };
  // link cũ `/chats/new/<hồ sơ>` vẫn vào trang mới, phần hồ sơ bị bỏ qua
  if (first === "new") return { kind: "new" };
  return { kind: "conversation", id: decodeURIComponent(first) };
}
