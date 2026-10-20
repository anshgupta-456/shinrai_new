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
import { calendarSyncPlan, calendarSyncedAt } from "../lib/google/calendarFreshness.ts";
import type { Product } from "../lib/product.ts";

const lastOnDemandSync = new Map<string, number>();
const SYNC_COOLDOWN_MS = 90_000;

/**
 * Wait for Google only when nothing has synced in this process yet; a stale calendar is refreshed in the BACKGROUND and the request
 * is answered from the store (calendarFreshness.ts). `sync` and `now` are injectable for tests.
 */
export async function ensureCalendarSynced(
    tenant: string,
    product: Product,
    deps: { sync?: (tenant: string, product: Product) => Promise<unknown>; now?: () => number; hasAccount?: () => boolean } = {},
): Promise<"waited" | "background" | "none"> {
    const hasAccount = deps.hasAccount ?? (() => openCredentialStore(tenant, product).getGoogleAccount() !== null);
    if (!hasAccount()) return "none";
    const sync = deps.sync ?? syncCalendarOnce;
    const now = (deps.now ?? Date.now)();
    const key = `${tenant}:${product}`;
    const lastSyncedAt = Math.max(lastOnDemandSync.get(key) ?? 0, calendarSyncedAt(tenant, product));
    const plan = calendarSyncPlan({ lastSyncedAt, now, cooldownMs: SYNC_COOLDOWN_MS });
    if (plan === "none") return "none";
    lastOnDemandSync.set(key, now); // claimed before it runs: a burst of requests starts one sync, not many
    const run = async () => {
        try {
            await sync(tenant, product);
        } catch (err) {
            if (err instanceof GoogleNotConnectedError) return;
            // eslint-disable-next-line no-console
            console.warn(
                `[calendar] on-demand sync failed for ${tenant}/${product}:`,
                (err as Error).message?.slice(0, 160),
            );
        }
    };
    if (plan === "wait") {
        await run();
        return "waited";
    }
    void run();
    return "background";
}

/** For tests. */
export function forgetOnDemandCalendarSyncs(): void {
    lastOnDemandSync.clear();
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
            await ensureCalendarSynced(tenant, product);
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
