/**
 * Client-side session JWT checks (exp only — signature verified by the BE).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

/** Decode JWT payload without verifying signature (exp gate only). */
export function decodeJwtPayload(token: string): Record<string, unknown> | null {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    try {
        const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
        const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
        const json = atob(padded);
        const parsed = JSON.parse(json) as Record<string, unknown>;
        return typeof parsed === "object" && parsed !== null ? parsed : null;
    } catch {
        return null;
    }
}

/** True when the token is missing, malformed, or past `exp`. */
export function isJwtExpired(token: string, skewMs = 30_000): boolean {
    if (!token) return true;
    const payload = decodeJwtPayload(token);
    if (!payload) return true;
    const exp = payload.exp;
    if (typeof exp !== "number" || !Number.isFinite(exp)) return true;
    return exp * 1000 <= Date.now() + skewMs;
}
