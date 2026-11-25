/**
 * oauth.ts — Google OAuth2 web-server flow (start URL, code exchange, refresh).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import { GOOGLE_SCOPES, googleOAuthConfig } from "./config.ts";

export interface OAuthState {
    tenant_id: string;
    product: string;
    nonce: string;
    exp: number;
    /** Product-scoped FE path to return after consent (e.g. /corporate/calendar). */
    return_to?: string;
    /** The signed-in person who clicked Connect. Only that person can finish the sign-in (see PendingGoogleLink). */
    principal?: string;
}

/** Allow only same-origin relative paths — blocks open redirects. */
export function sanitizeReturnTo(raw: unknown): string | undefined {
    if (typeof raw !== "string") return undefined;
    const path = raw.trim();
    if (!path.startsWith("/") || path.startsWith("//")) return undefined;
    if (path.includes("\\") || path.includes("\0") || path.includes("://")) return undefined;
    return path.slice(0, 512);
}

function stateSecret(): string {
    const s = process.env.SHINRAI_MOAT_SECRET;
    if (!s || s.length < 32) throw new Error("SHINRAI_MOAT_SECRET required for OAuth state");
    return s;
}

export function signOAuthState(payload: Omit<OAuthState, "exp"> & { exp?: number }): string {
    const body: OAuthState = {
        ...payload,
        exp: payload.exp ?? Date.now() + 10 * 60 * 1000,
    };
    const json = JSON.stringify(body);
    const sig = createHmac("sha256", stateSecret()).update(json).digest("base64url");
    return `${Buffer.from(json).toString("base64url")}.${sig}`;
}

export function verifyOAuthState(token: string): OAuthState | null {
    const dot = token.lastIndexOf(".");
    if (dot < 0) return null;
    const jsonB64 = token.slice(0, dot);
    const sig = token.slice(dot + 1);
    let json: string;
    try {
        json = Buffer.from(jsonB64, "base64url").toString("utf8");
    } catch {
        return null;
    }
    const expected = createHmac("sha256", stateSecret()).update(json).digest("base64url");
    try {
        if (
            sig.length !== expected.length ||
            !timingSafeEqual(Buffer.from(sig), Buffer.from(expected))
        ) {
            return null;
        }
    } catch {
        return null;
    }
    let parsed: OAuthState;
    try {
        parsed = JSON.parse(json) as OAuthState;
    } catch {
        return null;
    }
    if (typeof parsed.exp !== "number" || Date.now() > parsed.exp) return null;
    if (!parsed.tenant_id || !parsed.product || !parsed.nonce) return null;
    return parsed;
}

/**
 * A Google login that came back from consent and is not stored yet.
 *
 * The callback has no session, only the signed state, so on its own it cannot tell WHOSE browser came back. Someone with an
 * account here could start a Connect, send the Google link to a colleague, and the colleague's consent would attach the
 * colleague's mailbox to the sender's workspace. So the callback only holds the login under a fresh random code and sends the
 * browser to the app, where the person signed in there finishes it: it lands only when that person is the one who started it.
 * The sender never sees the code (it is only in the returning browser's address bar).
 */
export interface PendingGoogleLink {
    tenant_id: string;
    product: string;
    principal: string;
    email: string;
    /** Already encrypted (tokenStore.encryptSecret): the plain token is never held here. */
    encrypted_refresh: string;
    scopes: string;
    return_to: string;
    exp: number;
}

const pendingLinks = new Map<string, PendingGoogleLink>();
const PENDING_TTL_MS = 10 * 60 * 1000;
const PENDING_MAX = 200;
const PENDING_CODE_RE = /^[A-Za-z0-9_-]{20,64}$/;

/** Hold a returned login; the code goes to the browser, which finishes it with takePendingGoogleLink. */
export function stashPendingGoogleLink(link: Omit<PendingGoogleLink, "exp">, now: number = Date.now()): string {
    for (const [code, p] of pendingLinks) if (p.exp < now) pendingLinks.delete(code);
    while (pendingLinks.size >= PENDING_MAX) pendingLinks.delete(pendingLinks.keys().next().value as string);
    const code = randomBytes(24).toString("base64url");
    pendingLinks.set(code, { ...link, exp: now + PENDING_TTL_MS });
    return code;
}

/** The held login for a code, once: a second call (or an expired code) returns null. */
export function takePendingGoogleLink(code: unknown, now: number = Date.now()): PendingGoogleLink | null {
    if (typeof code !== "string" || !PENDING_CODE_RE.test(code)) return null;
    const link = pendingLinks.get(code) ?? null;
    pendingLinks.delete(code);
    return link && link.exp >= now ? link : null;
}

/** Nonces of states already used, until their state would have expired anyway. */
const usedNonces = new Map<string, number>();

/**
 * Use a verified state's nonce once. False when it was already used: a callback URL that leaked (browser history, a proxy
 * log) cannot be replayed within the state's ten minutes to land a second sign-in.
 */
export function claimOAuthNonce(state: OAuthState, now: number = Date.now()): boolean {
    for (const [nonce, exp] of usedNonces) if (exp < now) usedNonces.delete(nonce);
    if (usedNonces.has(state.nonce)) return false;
    usedNonces.set(state.nonce, state.exp);
    return true;
}

export function buildGoogleAuthUrl(state: string): string {
    const { clientId, redirectUri } = googleOAuthConfig();
    const params = new URLSearchParams({
        client_id: clientId,
        redirect_uri: redirectUri,
        response_type: "code",
        scope: GOOGLE_SCOPES,
        access_type: "offline",
        prompt: "consent",
        state,
    });
    return `https://accounts.google.com/o/oauth2/v2/auth?${params.toString()}`;
}

export interface TokenResponse {
    access_token: string;
    refresh_token?: string;
    expires_in: number;
    token_type: string;
    scope?: string;
}

export async function exchangeCode(code: string): Promise<TokenResponse> {
    const { clientId, clientSecret, redirectUri } = googleOAuthConfig();
    const res = await fetch("https://oauth2.googleapis.com/token", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({
            code,
            client_id: clientId,
            client_secret: clientSecret,
            redirect_uri: redirectUri,
            grant_type: "authorization_code",
        }),
    });
    if (!res.ok) {
        const text = await res.text();
        throw new Error(`Google token exchange failed: ${res.status} ${text.slice(0, 200)}`);
    }
    return (await res.json()) as TokenResponse;
}

/** Google refused the refresh. `errorCode` is Google's own: `invalid_grant` = the login expired or was revoked (the user must reconnect). */
export class GoogleTokenRefreshError extends Error {
    status: number;
    errorCode: string;
    constructor(status: number, errorCode: string, body: string) {
        super(`Google token refresh failed: ${status} ${body.slice(0, 200)}`);
        this.name = "GoogleTokenRefreshError";
        this.status = status;
        this.errorCode = errorCode;
    }
}

export async function refreshAccessToken(refreshToken: string): Promise<TokenResponse> {
    const { clientId, clientSecret } = googleOAuthConfig();
    const res = await fetch("https://oauth2.googleapis.com/token", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({
            refresh_token: refreshToken,
            client_id: clientId,
            client_secret: clientSecret,
            grant_type: "refresh_token",
        }),
        // a token endpoint that never answers must not hold a sync slot for ever
        signal: AbortSignal.timeout(20_000),
    });
    if (!res.ok) {
        const text = await res.text();
        let code = "";
        try {
            code = String((JSON.parse(text) as { error?: unknown }).error ?? "");
        } catch {
            /* not JSON: no code */
        }
        throw new GoogleTokenRefreshError(res.status, code, text);
    }
    return (await res.json()) as TokenResponse;
}

export async function fetchGoogleEmail(accessToken: string): Promise<string> {
    const res = await fetch("https://www.googleapis.com/oauth2/v2/userinfo", {
        headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (!res.ok) throw new Error("failed to fetch Google userinfo");
    const data = (await res.json()) as { email?: string };
    if (!data.email) throw new Error("Google userinfo missing email");
    return data.email;
}

export function newOAuthNonce(): string {
    return randomBytes(16).toString("hex");
}
