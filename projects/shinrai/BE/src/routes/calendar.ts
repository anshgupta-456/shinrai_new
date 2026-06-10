/**
 * routes/calendar.ts — read-only Calendar event list (ns-gated).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router, type Request, type Response } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getGoogleAccessToken, GoogleNotConnectedError } from "../lib/google/client.ts";
import * as gcal from "../lib/google/calendar.ts";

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
        try {
            const { accessToken } = await getGoogleAccessToken(tenantOf(res), product);
            const events = await gcal.listEvents(accessToken, from, to);
            res.json({ events });
        } catch (err) {
            if (err instanceof GoogleNotConnectedError) {
                res.status(502).json({ error: "google_not_connected" });
                return;
            }
            throw err;
        }
    });

    return router;
}
