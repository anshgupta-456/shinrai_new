import type { NextConfig } from "next";

const beTarget = process.env.CORE_API_PROXY_TARGET ?? "http://127.0.0.1:3051";
const factoryProxyTarget = process.env.FACTORY_PROXY_TARGET ?? "http://factory-open-design-proxy:7457";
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
        ].filter(Boolean),
    ),
).join(" ");

const securityHeaders = [
    {
        key: "Content-Security-Policy",
        value: [
            "default-src 'self'",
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
    // /factory is the Core cookie bridge, while /factory/ belongs to the
    // standalone Factory workspace. Do not collapse those two paths before
    // the private rewrite below can route the authenticated request.
    skipTrailingSlashRedirect: true,
    async headers() {
        return [{ source: "/(.*)", headers: securityHeaders }];
    },
    async rewrites() {
        return {
            // The exact /factory route is the Core launcher: it mints the
            // HttpOnly Factory bridge cookie. Every trailing-slash route is
            // then served by the isolated Factory proxy on shinrai-net. This
            // keeps the workflow intact when the edge tunnel's root host rule
            // would otherwise swallow the Factory path rule.
            beforeFiles: [
                {
                    source: "/factory/:path*",
                    has: [
                        {
                            type: "cookie",
                            key: "__Secure-shinrai-factory-session",
                        },
                    ],
                    destination: `${factoryProxyTarget}/factory/:path*`,
                },
            ],
            afterFiles: [
                { source: "/favicon.ico", destination: "/icon" },
                {
                    source: "/api/:path*",
                    has: [{ type: "cookie", key: "__Secure-shinrai-factory-session" }],
                    destination: `${factoryProxyTarget}/factory/api/:path*`,
                },
                {
                    source: "/artifacts/:path*",
                    has: [{ type: "cookie", key: "__Secure-shinrai-factory-session" }],
                    destination: `${factoryProxyTarget}/factory/artifacts/:path*`,
                },
                {
                    source: "/frames/:path*",
                    has: [{ type: "cookie", key: "__Secure-shinrai-factory-session" }],
                    destination: `${factoryProxyTarget}/factory/frames/:path*`,
                },
                {
                    source: "/app-icon.png",
                    has: [{ type: "cookie", key: "__Secure-shinrai-factory-session" }],
                    destination: `${factoryProxyTarget}/factory/app-icon.png`,
                },
                {
                    source: "/agent-icons/:path*",
                    has: [{ type: "cookie", key: "__Secure-shinrai-factory-session" }],
                    destination: `${factoryProxyTarget}/factory/agent-icons/:path*`,
                },
                {
                    source: "/remixicon.woff2",
                    has: [{ type: "cookie", key: "__Secure-shinrai-factory-session" }],
                    destination: `${factoryProxyTarget}/factory/remixicon.woff2`,
                },
                {
                    source: "/agent/:path*",
                    destination: `${beTarget}/agent/:path*`,
                },
                {
                    source: "/health",
                    destination: `${beTarget}/health`,
                },
            ],
        };
    },
};

export default nextConfig;
