import type { NextConfig } from "next";

const beTarget = process.env.CORE_API_PROXY_TARGET ?? "http://127.0.0.1:3001";

const nextConfig: NextConfig = {
    output: "standalone",
    reactStrictMode: true,
    async rewrites() {
        return [
            { source: "/favicon.ico", destination: "/icon" },
            {
                source: "/agent/:path*",
                destination: `${beTarget}/agent/:path*`,
            },
            {
                source: "/health",
                destination: `${beTarget}/health`,
            },
        ];
    },
};

export default nextConfig;
