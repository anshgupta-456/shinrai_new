/**
 * config.ts — Google OAuth env configuration (fail-closed when unset).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

export const GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar.events",
    "openid",
    "email",
].join(" ");

export function googleOAuthConfig(): {
    clientId: string;
    clientSecret: string;
    redirectUri: string;
} {
    const clientId = process.env.GOOGLE_OAUTH_CLIENT_ID;
    const clientSecret = process.env.GOOGLE_OAUTH_CLIENT_SECRET;
    const redirectUri = process.env.GOOGLE_OAUTH_REDIRECT_URI;
    if (!clientId || !clientSecret || !redirectUri) {
        throw new Error("Google OAuth not configured (GOOGLE_OAUTH_* env vars)");
    }
    return { clientId, clientSecret, redirectUri };
}

export function feOrigin(): string {
    return process.env.CORS_ORIGIN || "http://127.0.0.1:3137";
}

/** Demo tenants may execute outbound Gmail/Calendar writes after moat approval. */
export const DEMO_OUTBOUND_TENANTS = new Set(["tenant-corp-0001", "tenant-edu-0001"]);

export function assertOutboundAllowed(tenantId: string): void {
    if (!DEMO_OUTBOUND_TENANTS.has(tenantId)) {
        throw new Error(`outbound not enabled for tenant ${tenantId}`);
    }
}
