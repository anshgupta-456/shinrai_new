import type { NextConfig } from "next";

const beTarget = process.env.CORE_API_PROXY_TARGET ?? "http://127.0.0.1:3001";
const apiBase = process.env.NEXT_PUBLIC_SHINRAI_API_BASE ?? "";
const isDev = process.env.NODE_ENV !== "production";

function originOf(value: string): string {
    if (!value) return "";
    try {
        return new URL(value).origin;
    } catch {
        return "";
    }
}

const connectSrc = Array.from(
    new Set(
        [
            "'self'",
            // blob: is REQUIRED here, not merely convenient. Documents are held
            // as same-origin object URLs, and pdf.js reads them with fetch —
            // frame-src/object-src already allow blob: (which is why the old
            // browser-plugin <iframe src=blob:> worked), but a CSP without
            // blob: in connect-src blocks the read with "Failed to fetch", and
            // pdf.js surfaces that as "Unexpected server response (0)". It
            // widens nothing: a blob URL is minted by this origin's own code
            // and is unreachable from anywhere else.
            "blob:",
            "https://shinrai-api.shristyverse.com",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            originOf(beTarget),
            originOf(apiBase),
        ].filter(Boolean),
    ),
).join(" ");

const securityHeaders = [
    {
        key: "Content-Security-Policy",
        value: [
            "default-src 'self'",
            // Next needs 'unsafe-inline' for its bootstrap; dev additionally needs 'unsafe-eval' for HMR.
            `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "font-src 'self' data:",
            `connect-src ${connectSrc}`,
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
