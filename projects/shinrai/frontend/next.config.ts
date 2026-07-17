import type { NextConfig } from "next";

const beTarget = process.env.CORE_API_PROXY_TARGET ?? "http://127.0.0.1:3001";

const securityHeaders = [
    {
        key: "Content-Security-Policy",
        value: [
            "default-src 'self'",
            // Next.js dev mode needs 'unsafe-eval' + 'unsafe-inline' for HMR/bootstrap; production stays strict
            process.env.NODE_ENV === "development"
                ? "script-src 'self' 'unsafe-inline' 'unsafe-eval'"
                : "script-src 'self'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "font-src 'self' data:",
            "connect-src 'self' https://shinrai-api.shristyverse.com http://localhost:3001 http://127.0.0.1:3001",
            "frame-src 'self' blob:",
            "object-src 'self' blob:",
            "frame-ancestors 'none'",
            "media-src 'self' blob: data:",
            "worker-src 'self' blob:",
            "base-uri 'self'",
            "form-action 'self'",
        ].join("; "),
    },
    { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" },
    { key: "X-Frame-Options", value: "DENY" },
    { key: "X-Content-Type-Options", value: "nosniff" },
    { key: "Referrer-Policy", value: "no-referrer" },
    {
        key: "Permissions-Policy",
        value: "camera=(), geolocation=(), microphone=(self), payment=(), usb=()",
    },
];

const nextConfig: NextConfig = {
    output: "standalone",
    reactStrictMode: true,
    poweredByHeader: false,
    async headers() {
        return [{ source: "/(.*)", headers: securityHeaders }];
    },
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
