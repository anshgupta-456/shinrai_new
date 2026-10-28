/**
 * config.ts — Google OAuth env configuration (fail-closed when unset).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

import { getDb } from "../../db/shinraiDb.ts";
import { openCredentialStore } from "../localFirst/index.ts";
import type { Product } from "../product.ts";

export const GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar.events",
    // Read-only: the transcripts Google Meet already made of the owner's meetings (lib/google/meetTranscripts.ts).
    "https://www.googleapis.com/auth/meetings.space.readonly",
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
    // CORS_ORIGIN may carry a comma-separated allow-list (app.ts splits it for the
    // CORS middleware). The OAuth callback needs ONE browser origin to redirect
    // back to, so take the first entry — the joined string is not a valid URL.
    const first = (process.env.CORS_ORIGIN || "").split(",")[0]?.trim();
    return first || "http://127.0.0.1:3137";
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

/**
 * assertOutboundAllowed — gate Gmail/Calendar writes to namespaces that have
 * actually connected a Google account.
 *
 * SECURITY (founder directive 2026-06-14): outbound is permitted iff THIS exact
 * (tenant, product) namespace owns a connected google_account. Previously this
 * was a hardcoded demo allow-list of two shared tenants — which (a) blocked the
 * new per-user tenants from ever sending and (b) coupled "who can send" to a
 * static list instead of "who connected an account." Now it is namespace-correct
 * and fail-closed: empty tenant or no connected account → throw. The per-ns
 * token load already fail-closes; this is an explicit, named, per-account gate.
 * The HMAC approve-then-send moat still gates every individual send on top.
 */
export function assertOutboundAllowed(tenantId: string, product: Product): void {
    if (!tenantId) {
        throw new Error("outbound not enabled: empty tenant (fail-closed)");
    }
    if (!openCredentialStore(tenantId, product).getGoogleAccount()) {
        throw new Error(
            `outbound not enabled: no connected Google account for ${tenantId}/${product}`,
        );
    }
}
