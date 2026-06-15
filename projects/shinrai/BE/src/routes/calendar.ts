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
                // NOT an error — a tenant without Google simply has no calendar to
                // read. Honest-empty (200 []) like the inbox store routes, so the
                // calendar/meetings pages render an empty week instead of logging a
                // 502 (UI audit 2026-06-15). `connected:false` is additive for the FE.
                res.json({ events: [], connected: false });
                return;
            }
            // An upstream Google failure (403 scope/API-disabled, 5xx, network)
            // must NEVER escape the async handler — an unhandled rejection
            // kills the whole BE process (crashed live 2026-06-11). Fail closed.
            // eslint-disable-next-line no-console
            console.error("[calendar] Google upstream failed:", err);
            res.status(502).json({
                error: "google_upstream_failed",
                detail: err instanceof Error ? err.message : "unknown",
            });
        }
    });

    return router;
}
