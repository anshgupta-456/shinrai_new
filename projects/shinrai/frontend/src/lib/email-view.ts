/**
 * email-view.ts — the shared Email bucket selection (A6).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Email rail lives in the app SIDEBAR while the thread list lives in the
 * PAGE, so the selected bucket has to be readable from both without threading
 * props through the shell. A tiny external store is the right size for that —
 * far less machinery than context for a single string.
 *
 * `useSyncExternalStore` (not a context provider) so the sidebar and the page
 * subscribe independently and neither re-renders the other's tree.
 *
 * Bucket ids mirror the DETERMINISTIC classifier on the BE (`SmartBucket`) plus
 * the real Gmail folders and labels. Nothing here invents a category the backend
 * cannot actually populate.
 */
import { useSyncExternalStore } from "react";

/** Work-queue buckets — these map 1:1 onto the BE's deterministic classifier. */
export type WorkBucket =
    | "needs-reply"
    | "urgent"
    | "waiting-on"
    | "approvals"
    | "finance"
    | "security"
    | "meetings"
    | "tasks"
    | "team-updates"
    | "newsletters"
    | "fyi";

/** Mailbox views — real Gmail folders plus derived reads. */
export type ViewBucket = "unread" | "all" | "sent" | "drafts" | "archive";

export type EmailBucket = WorkBucket | ViewBucket | `label:${string}`;

/** The four that are real Gmail FOLDERS (the rest filter the inbox). */
export const FOLDER_BUCKETS: ReadonlySet<string> = new Set(["sent", "drafts", "archive"]);

/** Map a work bucket to the BE's `SmartBucket` id, when one exists. */
export const WORK_TO_SMART: Record<string, string | null> = {
    "needs-reply": "needs_reply",
    urgent: "urgent",
    "waiting-on": "waiting_on",
    approvals: "approvals",
    // Bank / payment / depository mail: transactions, statements, balances, receipts.
    finance: "finance",
    // One-time codes, verification links, password resets, sign-in alerts.
    security: "security",
    "team-updates": "team_updates",
    newsletters: "newsletters",
    fyi: "fyi",
    // `meetings` and `tasks` are NOT thread classifications — they are derived
    // from extracted calendar candidates and Actions respectively, so they are
    // resolved by thread-id set rather than by bucket membership.
    meetings: null,
    tasks: null,
};

export function labelOf(bucket: EmailBucket): string | null {
    return bucket.startsWith("label:") ? bucket.slice(6) : null;
}

let bucket: EmailBucket = "needs-reply";
const listeners = new Set<() => void>();

export function setEmailBucket(next: EmailBucket): void {
    if (next === bucket) return;
    bucket = next;
    listeners.forEach((l) => l());
}

export function getEmailBucket(): EmailBucket {
    return bucket;
}

export function useEmailBucket(): EmailBucket {
    return useSyncExternalStore(
        (cb) => {
            listeners.add(cb);
            return () => listeners.delete(cb);
        },
        () => bucket,
        () => bucket,
    );
}

/* ── rail data ────────────────────────────────────────────────────────────
   The Email rail renders in the SIDEBAR but its counts and labels are fetched by
   the PAGE. Publishing them through this store means the sidebar never issues a
   second `/inbox/briefing` or `/inbox/labels` call of its own — labels in
   particular cost real Gmail quota, so duplicating that fetch would be a
   self-inflicted rate limit. */

export interface EmailRailData {
    /** Per-bucket counts keyed by EmailBucket id. Absent = not countable. */
    counts: Partial<Record<string, number>>;
    unread: number;
    total: number;
    labels: { id: string; name: string }[];
}

const EMPTY_RAIL: EmailRailData = { counts: {}, unread: 0, total: 0, labels: [] };
let railData: EmailRailData = EMPTY_RAIL;
const railListeners = new Set<() => void>();

export function setEmailRailData(next: EmailRailData): void {
    railData = next;
    railListeners.forEach((l) => l());
}

/** Reset when leaving Email so a stale badge never outlives its page. */
export function clearEmailRailData(): void {
    if (railData === EMPTY_RAIL) return;
    railData = EMPTY_RAIL;
    railListeners.forEach((l) => l());
}

export function useEmailRailData(): EmailRailData {
    return useSyncExternalStore(
        (cb) => {
            railListeners.add(cb);
            return () => railListeners.delete(cb);
        },
        () => railData,
        () => railData,
    );
}

/**
 * Threads newest first, by the time of their latest message. Compared as TIME (a date is parsed, never compared as text, so a
 * different offset or format cannot put an older thread above a newer one); a thread with no usable date goes last; equal times keep
 * the order they arrived in. The mail lists used to re-sort by urgency after loading, which is why a list "was not in date order".
 */
export function sortNewestFirst<T extends { date: string }>(threads: readonly T[]): T[] {
    const time = (t: T): number => {
        const ms = Date.parse(t.date);
        return Number.isFinite(ms) ? ms : Number.NEGATIVE_INFINITY;
    };
    return threads
        .map((t, i) => ({ t, i, ms: time(t) }))
        .sort((a, b) => (a.ms === b.ms ? a.i - b.i : b.ms > a.ms ? 1 : -1))
        .map((x) => x.t);
}
