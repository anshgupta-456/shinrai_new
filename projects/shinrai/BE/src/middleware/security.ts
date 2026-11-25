/**
 * security.ts — response hardening headers and a general API rate limit.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The API serves JSON, file bytes and audio — never an HTML page it should let a browser run — so the headers say so: no
 * sniffing, no framing, no scripts, no referrer, no cross-origin reads of its resources. HSTS is sent only when the request
 * arrived over HTTPS (directly or via the tunnel), so a plain-HTTP dev server never pins a browser to HTTPS.
 */
import { createHash } from "node:crypto";
import type { NextFunction, Request, Response } from "express";

/** Set the hardening headers on every response. */
export function securityHeaders(req: Request, res: Response, next: NextFunction): void {
    res.setHeader("X-Content-Type-Options", "nosniff");
    res.setHeader("X-Frame-Options", "DENY");
    res.setHeader("Referrer-Policy", "no-referrer");
    res.setHeader("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
    res.setHeader("Cross-Origin-Resource-Policy", "same-site");
    res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
    res.setHeader("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()");
    res.setHeader("X-Permitted-Cross-Domain-Policies", "none");
    const proto = req.header("x-forwarded-proto");
    if (req.secure || proto === "https") {
        res.setHeader("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
    }
    next();
}

const WINDOW_MS = 60_000;

/** Requests per minute for one caller: SHINRAI_API_RATE_LIMIT, default 1200 (the UI polls every few seconds). 0 turns it off. Read when used. */
export function apiRateLimit(env: NodeJS.ProcessEnv = process.env): number {
    const raw = env.SHINRAI_API_RATE_LIMIT;
    if (raw === undefined || raw.trim() === "") return 1200;
    const n = Math.floor(Number(raw));
    return Number.isFinite(n) && n >= 0 ? n : 1200;
}

/** Paths that carry their own limits or are called by trusted infrastructure. */
function exempt(path: string): boolean {
    return path === "/health" || path.startsWith("/hooks/") || path.startsWith("/internal/");
}

const hits = new Map<string, { count: number; resetAt: number }>();

/** Test seam: forget every counted request. */
export function resetApiRateLimits(): void {
    hits.clear();
}

/** The caller: the bearer token (hashed, so it is never held) when there is one, else the TCP peer. */
function callerKey(req: Request): string {
    const auth = req.headers.authorization;
    if (typeof auth === "string" && auth.length > 7) {
        return `t:${createHash("sha256").update(auth).digest("hex").slice(0, 24)}`;
    }
    return `p:${req.socket?.remoteAddress ?? "unknown"}`;
}

/** Fixed-window limit per caller. Over the limit → 429 with Retry-After. */
export function apiRateLimiter(req: Request, res: Response, next: NextFunction): void {
    const max = apiRateLimit();
    if (max === 0 || exempt(req.path) || req.method === "OPTIONS") {
        next();
        return;
    }
    const now = Date.now();
    const key = callerKey(req);
    const rec = hits.get(key);
    if (!rec || now > rec.resetAt) {
        hits.set(key, { count: 1, resetAt: now + WINDOW_MS });
        if (hits.size > 20_000) {
            for (const [k, v] of hits) if (now > v.resetAt) hits.delete(k);
        }
        next();
        return;
    }
    rec.count += 1;
    if (rec.count > max) {
        res.setHeader("Retry-After", String(Math.max(1, Math.ceil((rec.resetAt - now) / 1000))));
        res.status(429).json({ error: "rate_limited", message: "too many requests, slow down" });
        return;
    }
    next();
}
