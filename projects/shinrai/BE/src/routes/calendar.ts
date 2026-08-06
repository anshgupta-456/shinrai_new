/**
 * routes/calendar.ts — read-only Calendar event list (ns-gated).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { openCredentialStore, openMirrorStore } from "../lib/localFirst/index.ts";
import { calendarRowToSummary } from "../lib/calendarEventApi.ts";
import { syncCalendarOnce } from "../lib/google/sync.ts";
import { GoogleNotConnectedError } from "../lib/google/client.ts";
import type { Product } from "../lib/product.ts";

const lastOnDemandSync = new Map<string, number>();
const SYNC_COOLDOWN_MS = 90_000;

async function ensureCalendarSynced(
    tenant: string,
    product: Product,
    from: string,
    to: string,
): Promise<void> {
    const h = openMirrorStore(tenant, product);
    if (!openCredentialStore(tenant, product).getGoogleAccount()) return;

    const cached = h.listCalendarEvents(from, to);
    const key = `${tenant}:${product}`;
    const now = Date.now();
    const last = lastOnDemandSync.get(key) ?? 0;
    if (cached.length > 0 && now - last < SYNC_COOLDOWN_MS) return;

    lastOnDemandSync.set(key, now);
    try {
        await syncCalendarOnce(tenant, product);
    } catch (err) {
        if (err instanceof GoogleNotConnectedError) return;
        // eslint-disable-next-line no-console
        console.warn(
            `[calendar] on-demand sync failed for ${tenant}/${product}:`,
            (err as Error).message?.slice(0, 160),
        );
    }
}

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
        const tenant = tenantOf(res);
        const h = openMirrorStore(tenant, product);
        const account = openCredentialStore(tenant, product).getGoogleAccount();
        const connected = account !== null;

        if (connected) {
            await ensureCalendarSynced(tenant, product, from, to);
        }

        const rows = h.listCalendarEvents(from, to);
        res.json({
            events: rows.map(calendarRowToSummary),
            connected,
            ...(account ? { email: account.email } : {}),
        });
    });

    return router;
}
