import type { NextConfig } from "next";

const nextConfig: NextConfig = {
    // nén gzip làm Next gom các event SSE khi proxy /api/v1 sang gateway nên chat mất realtime
    compress: false,
    // chuyển hướng ở tầng config thay vì gọi redirect() khi render app/page.tsx: tránh lỗi dev "'Home' cannot have a negative time stamp" của React 19
    async redirects() {
        return [{ source: "/", destination: "/chats", permanent: false }];
    },
    async rewrites() {
        const backendUrl = process.env.BACKEND_URL || "http://localhost:3040";
        return [
            {
                source: "/api/v1/:path*",
                destination: `${backendUrl}/api/v1/:path*`,
            },
        ];
    },
    allowedDevOrigins: ["*.day-la-hiep.site"],
    // proxy rewrite mặc định cắt sau 30s; gợi ý chẩn đoán (viết cả bệnh án) có thể lâu hơn, khớp timeout 180s của axios
    experimental: { proxyTimeout: 180000 },
};

export default nextConfig;
