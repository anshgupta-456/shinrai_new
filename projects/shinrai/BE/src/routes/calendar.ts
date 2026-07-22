/**
 * routes/calendar.ts — read-only Calendar event list (ns-gated).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";
import { openNs } from "../lib/nsDb.ts";

export function calendarRouter(): Router {
    const router = Router();

    router.get("/calendar/events", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const from = req.query.from;
        const to = req.query.to;
        if (typeof from !== "string" || typeof to !== "string") {
            res.status(400).json({ error: "from_and_to_required" });
            return;
        }
        const h = openNs(tenantOf(res), product);
        const account = h.getGoogleAccount();
        res.json({
            events: h.listCalendarEvents(from, to),
            connected: account !== null,
        });
    });

    return router;
}
