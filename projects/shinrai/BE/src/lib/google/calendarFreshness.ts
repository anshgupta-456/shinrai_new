/**
 * calendarFreshness.ts — when must a calendar request wait for Google, and when can it answer from the store?
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The poller syncs every connected calendar every ~3 minutes, so the store is nearly always current. The calendar route used to
 * also sync LIVE on every request whenever the requested window held no cached event — "empty" was read as "stale" — so a day with
 * nothing in it always paid a Google round trip (~1.2 s on the Home dashboard, on every load).
 *
 *   never synced in this process  -> wait   (the store may be empty only because nothing has run yet)
 *   synced within the cool-down   -> none   (answer from the store)
 *   older than the cool-down      -> background (answer from the store now; refresh for the next request)
 */

export type CalendarSyncPlan = "wait" | "none" | "background";

export function calendarSyncPlan(d: { lastSyncedAt: number; now: number; cooldownMs: number }): CalendarSyncPlan {
    if (d.lastSyncedAt <= 0) return "wait";
    if (d.now - d.lastSyncedAt < d.cooldownMs) return "none";
    return "background";
}

const syncedAt = new Map<string, number>();

/** Record that this mailbox's calendar was just synced (by the poller or on demand). */
export function noteCalendarSynced(tenant: string, product: string, at: number = Date.now()): void {
    syncedAt.set(`${tenant}:${product}`, at);
}

export function calendarSyncedAt(tenant: string, product: string): number {
    return syncedAt.get(`${tenant}:${product}`) ?? 0;
}

export function forgetCalendarSyncs(): void {
    syncedAt.clear();
}
