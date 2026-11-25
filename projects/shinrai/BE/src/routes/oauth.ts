/**
 * routes/oauth.ts — Google OAuth connect/disconnect + callback.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { openCredentialStore } from "../lib/localFirst/index.ts";
import { principalOf, productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import type { Product } from "../lib/product.ts";
import {
    GOOGLE_SCOPES,
    feOrigin,
    googleOAuthConfig,
    googleOAuthSetupHint,
} from "../lib/google/config.ts";
import {
    buildGoogleAuthUrl,
    claimOAuthNonce,
    exchangeCode,
    fetchGoogleEmail,
    newOAuthNonce,
    sanitizeReturnTo,
    signOAuthState,
    stashPendingGoogleLink,
    takePendingGoogleLink,
    verifyOAuthState,
} from "../lib/google/oauth.ts";
import { encryptSecret } from "../lib/google/tokenStore.ts";
import { forgetGoogleLogin, getGoogleAccessToken, GoogleReauthRequiredError } from "../lib/google/client.ts";

function handleFor(req: Request, res: Response) {
    const product = productOf(req, res);
    if (product === null) return null;
    res.setHeader("Cache-Control", "no-store");
    return { h: openCredentialStore(tenantOf(res), product), product };
}

export function oauthRouter(): Router {
    const router = Router();

    // GET /agent/oauth/google/setup-hint — GCP copy-paste values (no secrets).
    router.get("/oauth/google/setup-hint", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        res.json(googleOAuthSetupHint());
    });

    // GET /agent/oauth/google/status — connected account metadata.
    router.get("/oauth/google/status", requireAuth, async (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const account = ctx.h.getGoogleAccount();
        if (!account) {
            res.json({ connected: false });
            return;
        }
        const scopes = account.scopes.split(" ");
        // A stored login Google no longer honours (revoked, or a "Testing" app's 7-day refresh token) is still a row
        // here: the page must offer to reconnect, not say "Connected". One token check (cached about an hour).
        let loginExpired = false;
        try {
            await getGoogleAccessToken(tenantOf(res), ctx.product);
        } catch (err) {
            loginExpired = err instanceof GoogleReauthRequiredError;
        }
        // Permissions added since this account connected (e.g. reading Meet transcripts): a reconnect grants them.
        const missingScopes = GOOGLE_SCOPES.split(" ").filter(
            (s) => s.startsWith("https://") && !scopes.includes(s),
        );
        res.json({
            connected: true,
            email: account.email,
            connected_at: account.connected_at,
            scopes,
            login_expired: loginExpired,
            missing_scopes: missingScopes,
        });
    });

    // GET /agent/oauth/google/start — redirect to Google consent.
    router.get("/oauth/google/start", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        try {
            googleOAuthConfig();
        } catch {
            res.status(503).json({ error: "google_oauth_not_configured" });
            return;
        }
        const returnTo = sanitizeReturnTo(req.query.return_to);
        const state = signOAuthState({
            tenant_id: ctx.h.tenantId,
            product: ctx.product,
            nonce: newOAuthNonce(),
            principal: principalOf(res),
            ...(returnTo ? { return_to: returnTo } : {}),
        });
        const url = buildGoogleAuthUrl(state);
        // eslint-disable-next-line no-console
        console.log(`[oauth] google sign-in started for ${ctx.h.tenantId}/${ctx.product}`);
        res.json({ url });
    });

    // GET /agent/oauth/google/callback — browser redirect (no JWT; state carries ns).
    router.get("/oauth/google/callback", async (req, res) => {
        const code = req.query.code;
        const stateRaw = req.query.state;
        const err = req.query.error;
        // Every way back from Google is logged with its reason (never the code or the state themselves): a connect that
        // "did nothing" used to leave no trace at all.
        const refuse = (path: string, reason: string) => {
            // eslint-disable-next-line no-console
            console.warn(`[oauth] google sign-in did not complete: ${reason}`);
            res.redirect(`${feOrigin()}${path}?oauth=error&reason=${encodeURIComponent(reason)}`);
        };
        if (typeof err === "string") {
            refuse("/corporate/settings", err.slice(0, 80));
            return;
        }
        if (typeof code !== "string" || typeof stateRaw !== "string") {
            refuse("/corporate/settings", "missing_code");
            return;
        }
        const state = verifyOAuthState(stateRaw);
        if (!state) {
            refuse("/corporate/settings", "invalid_state");
            return;
        }
        if (!claimOAuthNonce(state)) {
            refuse("/corporate/settings", "state_already_used");
            return;
        }
        const product = state.product as Product;
        if (product !== "corporate" && product !== "education" && product !== "factory") {
            res.redirect(
                `${feOrigin()}/${product}/settings?oauth=error&reason=invalid_product`,
            );
            return;
        }
        const settingsPath = `/${product}/settings`;
        const successPath = sanitizeReturnTo(state.return_to) ?? settingsPath;
        // A state from before sign-ins were bound to a person (or a forged-shape one) cannot be finished by anyone.
        if (typeof state.principal !== "string" || state.principal.length === 0) {
            refuse(successPath, "invalid_state");
            return;
        }
        try {
            const tokens = await exchangeCode(code);
            if (!tokens.refresh_token) {
                refuse(successPath, "no_refresh_token");
                return;
            }
            const email = await fetchGoogleEmail(tokens.access_token);
            // Not stored yet: the browser that came back finishes it, signed in as the person who started it
            // (POST /agent/oauth/google/complete). See PendingGoogleLink for why.
            const pending = stashPendingGoogleLink({
                tenant_id: state.tenant_id,
                product,
                principal: state.principal,
                email,
                encrypted_refresh: encryptSecret(tokens.refresh_token),
                scopes: tokens.scope ?? GOOGLE_SCOPES,
                return_to: successPath,
            });
            // eslint-disable-next-line no-console
            console.log(`[oauth] google sign-in returned for ${state.tenant_id}/${product}: ${email}; waiting for the app to finish it`);
            res.redirect(`${feOrigin()}/${product}/oauth/google/complete?code=${encodeURIComponent(pending)}`);
        } catch (e) {
            // eslint-disable-next-line no-console
            console.error("[oauth] callback failed:", e);
            res.redirect(`${feOrigin()}${successPath}?oauth=error&reason=exchange_failed`);
        }
    });

    // POST /agent/oauth/google/complete { code } — the returning browser finishes the sign-in. It lands only when the person
    // signed in here is the one who clicked Connect, in the same workspace and product; anyone else's attempt discards it.
    router.post("/oauth/google/complete", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const pending = takePendingGoogleLink((req.body as { code?: unknown } | undefined)?.code);
        if (!pending) {
            res.status(410).json({ error: "link_expired", return_to: `/${ctx.product}/settings` });
            return;
        }
        if (pending.tenant_id !== tenantOf(res) || pending.product !== ctx.product || pending.principal !== principalOf(res)) {
            // eslint-disable-next-line no-console
            console.warn(
                `[oauth] a Google sign-in started by another account was finished from ${tenantOf(res)}/${ctx.product}; discarded`,
            );
            res.status(403).json({ error: "link_not_yours", return_to: `/${ctx.product}/settings` });
            return;
        }
        ctx.h.upsertGoogleAccount({
            email: pending.email,
            encrypted_refresh: pending.encrypted_refresh,
            scopes: pending.scopes,
        });
        forgetGoogleLogin(pending.tenant_id, ctx.product); // a reconnect clears a cached token and a "reconnect needed" verdict
        // eslint-disable-next-line no-console
        console.log(
            `[oauth] google connected for ${pending.tenant_id}/${ctx.product}: ${pending.email} (permissions: ${pending.scopes
                .split(" ")
                .map((s) => s.replace("https://www.googleapis.com/auth/", ""))
                .join(", ")})`,
        );
        res.json({ ok: true, email: pending.email, return_to: pending.return_to });
    });

    // DELETE /agent/oauth/google — disconnect.
    router.delete("/oauth/google", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const removed = ctx.h.deleteGoogleAccount();
        forgetGoogleLogin(tenantOf(res), ctx.product);
        res.json({ disconnected: removed > 0 });
    });

    return router;
}
