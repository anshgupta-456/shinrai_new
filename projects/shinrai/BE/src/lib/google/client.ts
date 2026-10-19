/**
 * client.ts — resolve access tokens for a tenant/product Google account.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * An access token lives about an hour. It used to be refreshed on EVERY call (each sync tick, each attachment, each inbox request), which
 * is a request to Google's token endpoint per call and a lot of them for a mailbox that is connected for ever. Tokens are now kept in
 * memory until shortly before they expire, and concurrent callers share one refresh.
 *
 * A login Google no longer honours (`invalid_grant`: revoked, or an app in "Testing" status whose refresh tokens last 7 days) is a state,
 * not a transient error: it throws GoogleReauthRequiredError (a GoogleNotConnectedError, so every route already answers
 * `google_not_connected` and the UI offers Connect Google), logs ONCE, and is not asked about again for REAUTH_BACKOFF_MS — until the user
 * reconnects (forgetGoogleLogin).
 */
import type { Product } from "../product.ts";
import { openCredentialStore } from "../localFirst/index.ts";
import { decryptSecret } from "./tokenStore.ts";
import { GoogleTokenRefreshError, refreshAccessToken, type TokenResponse } from "./oauth.ts";

export class GoogleNotConnectedError extends Error {
    constructor(message = "Google account not connected for this tenant") {
        super(message);
        this.name = "GoogleNotConnectedError";
    }
}

/** The stored login was revoked or has expired: connecting Google again is the only way out. */
export class GoogleReauthRequiredError extends GoogleNotConnectedError {
    constructor() {
        super("Google login expired or was revoked — reconnect Google");
        this.name = "GoogleReauthRequiredError";
    }
}

export const REAUTH_BACKOFF_MS = 30 * 60_000;
const EXPIRY_MARGIN_MS = 2 * 60_000;

export interface TokenProviderDeps {
    loadAccount(tenantId: string, product: Product): { encrypted_refresh: string; email: string } | null | undefined;
    decrypt(blob: string): string;
    refresh(refreshToken: string): Promise<TokenResponse>;
    now(): number;
    log(msg: string): void;
}

export function createTokenProvider(deps: TokenProviderDeps) {
    const tokens = new Map<string, { accessToken: string; email: string; expiresAt: number }>();
    const inflight = new Map<string, Promise<{ accessToken: string; email: string }>>();
    const reauthUntil = new Map<string, number>();
    const keyOf = (t: string, p: Product) => `${t}\u0000${p}`;

    async function fetchToken(tenantId: string, product: Product, key: string) {
        const account = deps.loadAccount(tenantId, product);
        if (!account) throw new GoogleNotConnectedError();
        try {
            const res = await deps.refresh(deps.decrypt(account.encrypted_refresh));
            const lifetimeMs = Math.max(Number(res.expires_in) || 0, 0) * 1000;
            tokens.set(key, { accessToken: res.access_token, email: account.email, expiresAt: deps.now() + lifetimeMs });
            reauthUntil.delete(key);
            return { accessToken: res.access_token, email: account.email };
        } catch (err) {
            if (err instanceof GoogleTokenRefreshError && err.errorCode === "invalid_grant") {
                tokens.delete(key);
                reauthUntil.set(key, deps.now() + REAUTH_BACKOFF_MS);
                deps.log(`[google] ${tenantId}/${product}: the Google login expired or was revoked — the user must reconnect Google (not retried for ${REAUTH_BACKOFF_MS / 60_000} min)`);
                throw new GoogleReauthRequiredError();
            }
            throw err; // a network error or a 5xx: transient, the next call tries again
        }
    }

    return {
        async getGoogleAccessToken(tenantId: string, product: Product): Promise<{ accessToken: string; email: string }> {
            const key = keyOf(tenantId, product);
            const now = deps.now();
            if ((reauthUntil.get(key) ?? 0) > now) throw new GoogleReauthRequiredError();
            const cached = tokens.get(key);
            if (cached && cached.expiresAt - EXPIRY_MARGIN_MS > now) return { accessToken: cached.accessToken, email: cached.email };
            const running = inflight.get(key);
            if (running) return running;
            const p = fetchToken(tenantId, product, key).finally(() => inflight.delete(key));
            inflight.set(key, p);
            return p;
        },
        /** The user connected (or reconnected) Google: forget a cached token and a "reconnect needed" verdict. */
        forgetGoogleLogin(tenantId: string, product: Product): void {
            const key = keyOf(tenantId, product);
            tokens.delete(key);
            reauthUntil.delete(key);
        },
        /** Namespaces whose login needs reconnecting right now (for the UI and the logs). */
        reauthRequired(): string[] {
            const now = deps.now();
            return [...reauthUntil.entries()].filter(([, until]) => until > now).map(([k]) => k.replace("\u0000", "/"));
        },
    };
}

const provider = createTokenProvider({
    loadAccount: (tenantId, product) => openCredentialStore(tenantId, product).getGoogleAccount(),
    decrypt: decryptSecret,
    refresh: refreshAccessToken,
    now: () => Date.now(),
    // eslint-disable-next-line no-console
    log: (msg) => console.warn(msg),
});

export const getGoogleAccessToken = provider.getGoogleAccessToken;
export const forgetGoogleLogin = provider.forgetGoogleLogin;
export const googleReauthRequired = provider.reauthRequired;
