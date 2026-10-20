/**
 * threadLive.ts — when does opening a thread need a live Gmail fetch, and what do we remember about a failed one?
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Opening a thread used to call Gmail live (3–4 s) almost every time: the route read "a message with no attachments" as "attachments
 * unknown" and fetched again, and a plain-text mail re-fetched for HTML on every open, because neither fact was stored. Now each stored
 * message carries `attachments`: '' = never fetched in full, a JSON array (possibly '[]') = fetched. A thread needs the network only
 * if some message was never fetched in full — once, after which everything (HTML and attachments) is in the store.
 */
import type { InboxAttachment } from "./gmail.ts";

/** True when some message of the thread was never fetched in full. */
export function needsLiveFetch(messages: ReadonlyArray<{ attachments?: string | null }>): boolean {
    return messages.some((m) => (m.attachments ?? "") === "");
}

/** The attachments a stored message knows about (undefined when none or when the stored value is unusable). */
export function storedAttachments(raw: string | null | undefined): InboxAttachment[] | undefined {
    if (!raw) return undefined;
    try {
        const v = JSON.parse(raw);
        if (!Array.isArray(v)) return undefined;
        const out = v.filter(
            (a): a is InboxAttachment =>
                a !== null && typeof a === "object" && typeof a.filename === "string" && typeof a.attachment_id === "string",
        );
        return out.length > 0 ? out : undefined;
    } catch {
        return undefined;
    }
}

/**
 * Remembers a failed live fetch for a while, so a thread Gmail refuses (deleted, 403, rate limited) is not retried — and logged — on
 * every open. In memory: a restart forgets it, which costs at most one retry per thread.
 */
export function createFailureMemo(opts: { ttlMs?: number; now?: () => number; max?: number } = {}) {
    const ttlMs = opts.ttlMs ?? 5 * 60_000;
    const now = opts.now ?? Date.now;
    const max = opts.max ?? 5_000;
    const failedAt = new Map<string, number>();
    return {
        recent(key: string): boolean {
            const at = failedAt.get(key);
            if (at === undefined) return false;
            if (now() - at >= ttlMs) {
                failedAt.delete(key);
                return false;
            }
            return true;
        },
        note(key: string): void {
            if (failedAt.size >= max) failedAt.clear();
            failedAt.set(key, now());
        },
        size: () => failedAt.size,
    };
}
