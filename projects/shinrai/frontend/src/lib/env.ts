/**
 * env.ts — local vs production API/app origins (single source for Email, Calendar, etc.).
 * Set in `frontend/.env.local`:
 *   NEXT_PUBLIC_SHINRAI_API_BASE=http://127.0.0.1:3001
 *   CORE_API_PROXY_TARGET=http://127.0.0.1:3001
 *   NEXT_PUBLIC_SHINRAI_APP_ORIGIN=http://127.0.0.1:3137
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

export const DEFAULT_LOCAL_API_PORT = 3001;
export const DEFAULT_LOCAL_FE_PORT = 3137;
export const DEFAULT_LOCAL_API_BASE = `http://127.0.0.1:${DEFAULT_LOCAL_API_PORT}`;
export const DEFAULT_LOCAL_APP_ORIGIN = `http://127.0.0.1:${DEFAULT_LOCAL_FE_PORT}`;

export const PROD_API_BASE = "https://shinrai-api.shristyverse.com";
export const PROD_APP_ORIGIN = "https://shinrai.shristyverse.com";

export function isLocalHostname(hostname: string): boolean {
    return hostname === "localhost" || hostname === "127.0.0.1";
}

/** Core-BE origin for browser-direct /agent calls (email, calendar, ingest, OAuth). */
export function resolveApiBase(): string {
    const fromEnv = process.env.NEXT_PUBLIC_SHINRAI_API_BASE?.replace(/\/+$/, "");
    if (fromEnv) return fromEnv;
    if (typeof window !== "undefined" && isLocalHostname(window.location.hostname)) {
        return DEFAULT_LOCAL_API_BASE;
    }
    return PROD_API_BASE;
}

/** Browser app origin (OAuth return paths, setup hints). */
export function resolveAppOrigin(): string {
    const fromEnv = process.env.NEXT_PUBLIC_SHINRAI_APP_ORIGIN?.replace(/\/+$/, "");
    if (fromEnv) return fromEnv;
    if (typeof window !== "undefined") {
        return window.location.origin;
    }
    return DEFAULT_LOCAL_APP_ORIGIN;
}

export function googleOAuthCallbackUrl(): string {
    return `${resolveApiBase()}/agent/oauth/google/callback`;
}
