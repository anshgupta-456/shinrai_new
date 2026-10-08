/**
 * routes/imap.ts — connect/disconnect an on-prem IMAP/SMTP account + status.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The on-prem twin of routes/oauth.ts. A user supplies their mail-server
 * settings (or just address+password for a known provider); the BE validates,
 * TEST-CONNECTS before storing, encrypts the password (AES-256-GCM), and lands
 * the account in the ns-gated imap_accounts vault. Reads sync into the same
 * inbox tables as Gmail; sends still go through the HMAC approve-then-send moat.
 *
 * Sacred invariants: ns from the verified JWT (never the body); product from the
 * header; fail-closed on bad input or a failed test-connect; the password is
 * never returned by any endpoint.
 */
import { Router, type Request, type Response } from "express";
import { getDb } from "../db/shinraiDb.ts";
import { openCredentialStore } from "../lib/localFirst/index.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { buildImapAccountConfig, ImapConfigError } from "../lib/imap/imapConfig.ts";
import { assertMailHostAllowed } from "../lib/imap/mailHostGuard.ts";
import { testImapConnection, syncImapInboxOnce } from "../lib/imap/imapClient.ts";
import { encryptSecret } from "../lib/google/tokenStore.ts";
import { hasCredentialEncryption } from "../lib/cryptoKeys.ts";

function handleFor(req: Request, res: Response) {
    const product = productOf(req, res);
    if (product === null) return null;
    res.setHeader("Cache-Control", "no-store");
    return { h: openCredentialStore(tenantOf(res), product), product };
}

export function imapRouter(): Router {
    const router = Router();

    // GET /agent/imap/status — connected account metadata (NEVER the password).
    router.get("/imap/status", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const account = ctx.h.getImapAccount();
        if (!account) {
            res.json({ connected: false });
            return;
        }
        res.json({
            connected: true,
            address: account.address,
            imap_host: account.imap_host,
            imap_port: account.imap_port,
            smtp_host: account.smtp_host,
            smtp_port: account.smtp_port,
            connected_at: account.connected_at,
        });
    });

    // POST /agent/imap/connect — validate → test-connect → encrypt → store.
    router.post("/imap/connect", requireAuth, async (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;

        // F11: SHINRAI_CRED_ENC_KEY (preferred) or legacy SHINRAI_MOAT_SECRET.
        if (!hasCredentialEncryption()) {
            res.status(503).json({ error: "imap_unavailable", message: "credential encryption not configured" });
            return;
        }

        let config;
        try {
            config = buildImapAccountConfig((req.body || {}) as Record<string, unknown>);
            // a NAME pointing at loopback / link-local is refused like the literal would be (mailHostGuard.ts)
            await assertMailHostAllowed(config.imapHost, "imapHost");
            await assertMailHostAllowed(config.smtpHost, "smtpHost");
        } catch (e) {
            if (e instanceof ImapConfigError) {
                res.status(400).json({ error: "invalid_config", code: e.code, message: e.message });
                return;
            }
            throw e;
        }

        // Fail-closed: never persist creds we couldn't actually authenticate.
        try {
            await testImapConnection(config);
        } catch (e) {
            res.status(400).json({
                error: "connect_failed",
                message: "could not connect to the IMAP server with these settings",
                detail: (e as Error).message?.slice(0, 200),
            });
            return;
        }

        ctx.h.upsertImapAccount({
            address: config.address,
            imap_host: config.imapHost,
            imap_port: config.imapPort,
            imap_secure: config.imapSecure,
            smtp_host: config.smtpHost,
            smtp_port: config.smtpPort,
            smtp_secure: config.smtpSecure,
            username: config.username,
            encrypted_password: encryptSecret(config.password),
        });

        // Best-effort first sync so the inbox isn't empty on the first view.
        let synced = 0;
        try {
            const r = await syncImapInboxOnce(tenantOf(res), ctx.product);
            synced = r.messages_synced;
        } catch (e) {
            // eslint-disable-next-line no-console
            console.warn("[imap] first sync failed (isolated):", (e as Error).message);
        }

        res.json({ connected: true, address: config.address, synced });
    });

    // POST /agent/imap/sync — trigger a manual sync for this ns.
    router.post("/imap/sync", requireAuth, async (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        if (!ctx.h.getImapAccount()) {
            res.status(404).json({ error: "not_connected" });
            return;
        }
        try {
            const r = await syncImapInboxOnce(tenantOf(res), ctx.product);
            res.json({ ok: true, ...r });
        } catch (e) {
            res.status(502).json({ error: "sync_failed", message: (e as Error).message?.slice(0, 200) });
        }
    });

    // DELETE /agent/imap — disconnect (removes stored creds).
    router.delete("/imap", requireAuth, (req, res) => {
        const ctx = handleFor(req, res);
        if (!ctx) return;
        const removed = ctx.h.deleteImapAccount();
        res.json({ disconnected: removed > 0 });
    });

    return router;
}
