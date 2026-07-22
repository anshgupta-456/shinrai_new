/**
 * Drawings cockpit — deck Use case ① (FACTORY only).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router } from "express";
import { getDb } from "../db/shinraiDb.ts";
import { openNs } from "../lib/nsDb.ts";
import { DRAWING_THREAD_LABEL } from "../lib/drawingEmailHook.ts";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";

export function drawingsRouter(): Router {
    const router = Router();

    router.get("/drawings/threads", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (!product) return;
        if (product !== "factory") {
            res.status(403).json({ error: "product_mismatch", message: "Drawings require product=factory" });
            return;
        }

        const tenantId = tenantOf(res);
        const limit = Math.min(Math.max(Number(req.query.limit) || 20, 1), 50);
        const h = openNs(tenantId, product);
        const threads = h.listInboxThreadsByLabel(DRAWING_THREAD_LABEL, limit);

        res.json({
            threads: threads.map((t) => ({
                thread_id: t.thread_id,
                subject: t.subject,
                snippet: t.snippet,
                last_message_at: t.last_message_at,
                unread: Boolean(t.unread),
            })),
        });
    });

    return router;
}
