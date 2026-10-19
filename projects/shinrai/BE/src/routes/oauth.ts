/**
 * routes/oauth.ts — Google OAuth connect/disconnect + callback.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { openCredentialStore } from "../lib/localFirst/index.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import type { Product } from "../lib/product.ts";
import {
    GOOGLE_SCOPES,
    feOrigin,
    googleOAuthConfig,
    googleOAuthSetupHint,
} from "../lib/google/config.ts";
import {
    buildGoogleAuthUrl,
    exchangeCode,
    fetchGoogleEmail,
    newOAuthNonce,
    sanitizeReturnTo,
    signOAuthState,
    verifyOAuthState,
} from "../lib/google/oauth.ts";
import { encryptSecret } from "../lib/google/tokenStore.ts";
import { forgetGoogleLogin } from "../lib/google/client.ts";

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
    router.get("/oauth/google/status", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const account = ctx.h.getGoogleAccount();
        if (!account) {
            res.json({ connected: false });
            return;
        }
        res.json({
            connected: true,
            email: account.email,
            connected_at: account.connected_at,
            scopes: account.scopes.split(" "),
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
            ...(returnTo ? { return_to: returnTo } : {}),
        });
        const url = buildGoogleAuthUrl(state);
        res.json({ url });
    });

    // GET /agent/oauth/google/callback — browser redirect (no JWT; state carries ns).
    router.get("/oauth/google/callback", async (req, res) => {
        const code = req.query.code;
        const stateRaw = req.query.state;
        const err = req.query.error;
        if (typeof err === "string") {
            res.redirect(
                `${feOrigin()}/corporate/settings?oauth=error&reason=${encodeURIComponent(err)}`,
            );
            return;
        }
        if (typeof code !== "string" || typeof stateRaw !== "string") {
            res.redirect(`${feOrigin()}/corporate/settings?oauth=error&reason=missing_code`);
            return;
        }
        const state = verifyOAuthState(stateRaw);
        if (!state) {
            res.redirect(`${feOrigin()}/corporate/settings?oauth=error&reason=invalid_state`);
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
        try {
            const tokens = await exchangeCode(code);
            if (!tokens.refresh_token) {
                res.redirect(
                    `${feOrigin()}${successPath}?oauth=error&reason=no_refresh_token`,
                );
                return;
            }
            const email = await fetchGoogleEmail(tokens.access_token);
            const h = openCredentialStore(state.tenant_id, product);
            h.upsertGoogleAccount({
                email,
                encrypted_refresh: encryptSecret(tokens.refresh_token),
                scopes: tokens.scope ?? GOOGLE_SCOPES,
            });
            forgetGoogleLogin(state.tenant_id, product); // a reconnect clears a cached token and a "reconnect needed" verdict
            res.redirect(`${feOrigin()}${successPath}?oauth=ok`);
        } catch (e) {
            // eslint-disable-next-line no-console
            console.error("[oauth] callback failed:", e);
            res.redirect(`${feOrigin()}${successPath}?oauth=error&reason=exchange_failed`);
        }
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
