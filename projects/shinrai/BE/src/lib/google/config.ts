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

/** Canonical redirect URIs — API direct (preferred) + FE proxy. */
export const GOOGLE_REDIRECT_URI_API =
    "https://shinrai-api.shristyverse.com/agent/oauth/google/callback";
export const GOOGLE_REDIRECT_URI_FE =
    "https://shinrai.shristyverse.com/agent/oauth/google/callback";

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

/** All redirect URIs to register in GCP (active env + canonical pair). */
export function recommendedRedirectUris(): string[] {
    const active = process.env.GOOGLE_OAUTH_REDIRECT_URI;
    const fe = feOrigin().replace(/\/$/, "");
    const api =
        process.env.SHINRAI_API_PUBLIC_ORIGIN?.replace(/\/$/, "") ||
        "https://shinrai-api.shristyverse.com";
    const candidates = [
        active,
        GOOGLE_REDIRECT_URI_API,
        GOOGLE_REDIRECT_URI_FE,
        `${api}/agent/oauth/google/callback`,
        `${fe}/agent/oauth/google/callback`,
    ].filter((u): u is string => typeof u === "string" && u.length > 0);
    return [...new Set(candidates)];
}

/** Non-secret GCP setup values for the UI helper (auth required; no client secret). */
export function googleOAuthSetupHint(): {
    redirect_uri: string | null;
    redirect_uri_alternate: string;
    redirect_uris_recommended: string[];
    javascript_origin: string;
    client_id_prefix: string | null;
    configured: boolean;
} {
    const clientId = process.env.GOOGLE_OAUTH_CLIENT_ID;
    const redirectUri = process.env.GOOGLE_OAUTH_REDIRECT_URI ?? null;
    const configured = Boolean(
        clientId && process.env.GOOGLE_OAUTH_CLIENT_SECRET && redirectUri,
    );
    const alternate =
        redirectUri === GOOGLE_REDIRECT_URI_API
            ? GOOGLE_REDIRECT_URI_FE
            : GOOGLE_REDIRECT_URI_API;
    return {
        redirect_uri: redirectUri,
        redirect_uri_alternate: alternate,
        redirect_uris_recommended: recommendedRedirectUris(),
        javascript_origin: feOrigin().replace(/\/$/, ""),
        client_id_prefix: clientId
            ? clientId.includes("-")
                ? clientId.split("-")[0]!
                : clientId.slice(0, 12)
            : null,
        configured,
    };
}

/** Demo tenants may execute outbound Gmail/Calendar writes after moat approval. */
export const DEMO_OUTBOUND_TENANTS = new Set(["tenant-corp-0001", "tenant-edu-0001"]);

export function assertOutboundAllowed(tenantId: string): void {
    if (!DEMO_OUTBOUND_TENANTS.has(tenantId)) {
        throw new Error(`outbound not enabled for tenant ${tenantId}`);
    }
}
