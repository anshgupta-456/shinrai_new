/**
 * routes/inbox.ts — read-only Gmail thread list/detail (ns-gated).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getGoogleAccessToken, GoogleNotConnectedError } from "../lib/google/client.ts";
import * as gmail from "../lib/google/gmail.ts";

export function inboxRouter(): Router {
    const router = Router();

    async function access(req: Request, res: Response) {
        const product = productOf(req, res);
        if (product === null) return null;
        res.setHeader("Cache-Control", "no-store");
        try {
            return await getGoogleAccessToken(tenantOf(res), product);
        } catch (err) {
            if (err instanceof GoogleNotConnectedError) {
                res.status(502).json({ error: "google_not_connected" });
                return null;
            }
            throw err;
        }
    }

    // An upstream Gmail failure must NEVER escape the async handler — an
    // unhandled rejection kills the whole BE process (the calendar twin
    // crashed live 2026-06-11). Fail closed with a 502 body instead.
    function upstream502(res: Response, where: string, err: unknown) {
        // eslint-disable-next-line no-console
        console.error(`[inbox] Google upstream failed (${where}):`, err);
        const msg = err instanceof Error ? err.message : "";
        // Gmail quota/rate responses (403 rateLimitExceeded / 429) → honest 429
        // so the FE can say "rate limited" instead of a blank inbox.
        if (/\b(429|rateLimitExceeded|quota)\b/i.test(msg)) {
            res.status(429).json({ error: "gmail_rate_limited" });
            return;
        }
        res.status(502).json({
            error: "google_upstream_failed",
            detail: msg || "unknown",
        });
    }

    router.get("/inbox/threads", requireAuth, async (req, res) => {
        const tok = await access(req, res);
        if (!tok) return;
        const max = Math.min(Number(req.query.limit) || 50, 100);
        try {
            const threads = await gmail.listThreads(tok.accessToken, max);
            res.json({ threads });
        } catch (err) {
            upstream502(res, "listThreads", err);
        }
    });

    router.get("/inbox/threads/:id", requireAuth, async (req, res) => {
        const tok = await access(req, res);
        if (!tok) return;
        try {
            const thread = await gmail.getThread(tok.accessToken, req.params.id);
            res.json({ thread });
        } catch (err) {
            upstream502(res, "getThread", err);
        }
    });

    return router;
}
