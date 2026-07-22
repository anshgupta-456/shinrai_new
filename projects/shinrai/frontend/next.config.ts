import type { NextConfig } from "next";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { DEFAULT_LOCAL_API_BASE, DEFAULT_LOCAL_APP_ORIGIN } from "./src/lib/env";

const frontendDir = path.dirname(fileURLToPath(import.meta.url));
/** npm workspaces root — owns the lockfile Next should trace, not parent folders. */
const workspaceRoot = path.join(frontendDir, "..");

const beTarget =
    process.env.CORE_API_PROXY_TARGET ??
    process.env.NEXT_PUBLIC_SHINRAI_API_BASE ??
    DEFAULT_LOCAL_API_BASE;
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
            "https://shinrai-api.shristyverse.com",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            "http://localhost:3051",
            "http://127.0.0.1:3051",
            originOf(beTarget),
            originOf(apiBase),
            DEFAULT_LOCAL_API_BASE,
            DEFAULT_LOCAL_APP_ORIGIN,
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
    outputFileTracingRoot: workspaceRoot,
    turbopack: {
        root: workspaceRoot,
    },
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
