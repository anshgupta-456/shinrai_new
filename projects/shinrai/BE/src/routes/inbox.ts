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

    router.get("/inbox/threads", requireAuth, async (req, res) => {
        const tok = await access(req, res);
        if (!tok) return;
        const max = Math.min(Number(req.query.limit) || 50, 100);
        const threads = await gmail.listThreads(tok.accessToken, max);
        res.json({ threads });
    });

    router.get("/inbox/threads/:id", requireAuth, async (req, res) => {
        const tok = await access(req, res);
        if (!tok) return;
        const thread = await gmail.getThread(tok.accessToken, req.params.id);
        res.json({ thread });
    });

    return router;
}
