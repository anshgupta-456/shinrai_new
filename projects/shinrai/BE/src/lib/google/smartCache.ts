/**
 * smartCache.ts — classify a thread once, not on every request.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The inbox list, the header counts, the briefing and the sidebar each classified EVERY synced thread on every page load:
 * on a backfilled mailbox (4,383 threads) that was ~7 s each, 3.8 s of it reading 200 MB of HTML the rules never look at, and the
 * single-threaded backend answered nothing else meanwhile — the Email and Home pages sat on their demo data for a minute.
 *
 * A classification depends only on the thread row, the owner's address, who they write to, the model's stored opinion, the cached
 * urgency and the clock (age windows, which move by the hour). That is the cache key; when it has not changed the stored result is
 * returned without reading a single message. `loadMessages` is called only on a miss, and reads a lean copy (no HTML).
 */

import type { InboxMessageRow } from "../../types/shinraiDb.d.ts";
import type { Correspondents } from "./correspondents.ts";
import { classifyThread, type ClassifyInput, type SmartClassification } from "./smartInbox.ts";

interface Entry {
    sig: string;
    smart: SmartClassification;
}

const caches = new Map<string, Map<string, Entry>>();
const MAX_PER_NAMESPACE = 50_000;

export interface CachedClassifyArgs {
    /** The mailbox: `${tenant}:${product}`. */
    ns: string;
    thread: ClassifyInput["thread"] & { message_count?: number };
    /** Called only when the cache cannot answer. */
    loadMessages(): Pick<InboxMessageRow, "from_addr" | "to_addrs" | "sent_at" | "body_text" | "snippet">[];
    myAddress: string;
    nowIso: string;
    correspondents?: Correspondents;
    aiNeedsReply?: boolean | null;
    cachedUrgency?: string | null;
    followUpAfterDays?: number;
}

/** Everything the result depends on. The clock enters by the hour: age windows are whole days, so a classification is at most an hour stale. */
export function classificationKey(a: CachedClassifyArgs): string {
    const t = a.thread;
    return [
        t.last_message_at,
        t.unread,
        t.labels,
        t.message_count ?? "",
        t.subject,
        t.snippet,
        a.myAddress,
        a.correspondents?.version ?? "",
        a.aiNeedsReply === undefined ? "" : String(a.aiNeedsReply),
        a.cachedUrgency ?? "",
        a.followUpAfterDays ?? "",
        a.nowIso.slice(0, 13),
    ].join("\u0001");
}

export function classifyThreadCached(a: CachedClassifyArgs): SmartClassification {
    let ns = caches.get(a.ns);
    if (!ns) {
        ns = new Map();
        caches.set(a.ns, ns);
    }
    const sig = classificationKey(a);
    const hit = ns.get(a.thread.thread_id);
    if (hit && hit.sig === sig) return hit.smart;
    const smart = classifyThread({
        thread: a.thread,
        messages: a.loadMessages(),
        myAddress: a.myAddress,
        nowIso: a.nowIso,
        ...(a.correspondents ? { correspondents: a.correspondents } : {}),
        ...(a.aiNeedsReply !== undefined ? { aiNeedsReply: a.aiNeedsReply } : {}),
        ...(a.cachedUrgency !== undefined ? { cachedUrgency: a.cachedUrgency } : {}),
        ...(a.followUpAfterDays !== undefined ? { followUpAfterDays: a.followUpAfterDays } : {}),
    });
    if (ns.size >= MAX_PER_NAMESPACE) ns.clear();
    ns.set(a.thread.thread_id, { sig, smart });
    return smart;
}

/** How many classifications are held for a mailbox (tests, and the log line after a warm-up). */
export function cachedClassifications(ns: string): number {
    return caches.get(ns)?.size ?? 0;
}

export function forgetClassifications(ns?: string): void {
    if (ns === undefined) caches.clear();
    else caches.delete(ns);
}

// ── the ONE way every surface classifies a set of inbox threads ──────────────────────────────────────────────────────

import type { EmailAiCacheRow, InboxThreadRow } from "../../types/shinraiDb.d.ts";
import { aiOpinionsFor } from "./aiOpinion.ts";
import { knownCorrespondents } from "./correspondents.ts";

/** What classifying a set of threads reads from the store. Both store implementations have all of it. */
export interface InboxClassifyStore {
    listThreadMessagesLite(threadId: string): InboxMessageRow[];
    mapLatestMessageIdsForThreads(threadIds: string[]): Map<string, string>;
    getEmailAiCaches(messageIds: string[]): Map<string, EmailAiCacheRow>;
    getEmailOpinions(messageIds: string[]): Map<string, { needs_reply: boolean; why: string }>;
    listRecipientsOfMessagesFrom(address: string): string[];
}

export interface ClassifiedInbox {
    /** thread_id → its classification. */
    byThread: Map<string, SmartClassification>;
    /** thread_id → newest message id (to look up its AI cache). */
    latestByThread: Map<string, string>;
    /** message_id → the model's cached triage for it (summary, urgency ...). */
    aiCaches: Map<string, EmailAiCacheRow>;
}

/**
 * Classify `threads` for one mailbox with the SAME inputs on every surface — the list page, the header counts, the briefing and the
 * warm-up — so they agree and share the cache. Inputs: the owner's correspondents, the model's stored opinion, the cached urgency.
 * Cheap on a warm cache: no message is read for an unchanged thread.
 */
export function classifyInbox(
    h: InboxClassifyStore,
    o: { ns: string; threads: InboxThreadRow[]; myAddress: string; nowIso: string; followUpAfterDays?: number },
): ClassifiedInbox {
    const ids = o.threads.map((t) => t.thread_id);
    const latestByThread = h.mapLatestMessageIdsForThreads(ids);
    const aiCaches = h.getEmailAiCaches([...new Set(latestByThread.values())]);
    const correspondents = knownCorrespondents(h, o.ns, o.myAddress);
    const opinions = aiOpinionsFor(h, ids);
    const byThread = new Map<string, SmartClassification>();
    for (const t of o.threads) {
        const messageId = latestByThread.get(t.thread_id);
        const cache = messageId ? aiCaches.get(messageId) : undefined;
        byThread.set(
            t.thread_id,
            classifyThreadCached({
                ns: o.ns,
                thread: t,
                loadMessages: () => h.listThreadMessagesLite(t.thread_id),
                myAddress: o.myAddress,
                nowIso: o.nowIso,
                correspondents,
                aiNeedsReply: opinions.get(t.thread_id) ?? null,
                cachedUrgency: cache?.urgency ?? null,
                ...(o.followUpAfterDays !== undefined ? { followUpAfterDays: o.followUpAfterDays } : {}),
            }),
        );
    }
    return { byThread, latestByThread, aiCaches };
}

/**
 * Fill the cache for a whole mailbox in the background, yielding to the event loop every `chunk` threads so a request that
 * arrives meanwhile is answered between chunks. Run after a sync (new mail changed some threads) and once at boot, so the first page
 * load finds the work done. Resolves with the number of classifications held.
 */
export async function warmSmartCache(
    h: InboxClassifyStore & { listInboxThreads(limit?: number): InboxThreadRow[] },
    o: { ns: string; myAddress: string; chunk?: number; nowIso?: string },
): Promise<number> {
    if (o.myAddress === "") return 0;
    const chunk = Math.max(1, o.chunk ?? 200);
    const nowIso = o.nowIso ?? new Date().toISOString();
    const threads = h.listInboxThreads(50_000);
    for (let i = 0; i < threads.length; i += chunk) {
        classifyInbox(h, { ns: o.ns, threads: threads.slice(i, i + chunk), myAddress: o.myAddress, nowIso });
        await new Promise<void>((resolve) => setImmediate(resolve));
    }
    return cachedClassifications(o.ns);
}
