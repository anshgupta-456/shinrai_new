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
    /** The clock hour the answer was computed at (`YYYY-MM-DDTHH`). */
    hour: string;
    smart: SmartClassification;
}

const caches = new Map<string, Map<string, Entry>>();
const MAX_PER_NAMESPACE = 50_000;

/**
 * Every synced thread a surface classifies: the list's filtered views, the header counts, the briefing and the warm-up all read the
 * whole inbox, so their counts agree with "All Threads". Capping them at 5,000 left the oldest threads of a larger mailbox out of
 * every smart view, and the list said "of 5,000" for a mailbox of 5,364.
 */
export const WHOLE_INBOX = MAX_PER_NAMESPACE;

/**
 * How many hours old a request may take a classification whose only change is the clock. The hour is in the answer because age
 * windows move, but they are whole days, so an answer a few hours old is still right — while recomputing a whole mailbox the first
 * time a page loads after the hour turns held the single-threaded backend for up to 90 s (5,364 threads), and every page then
 * timed out. The warm-up after each sync (every ~3 minutes) refreshes those answers in the background, between requests.
 */
export const REQUEST_STALE_HOURS = 6;

function clockHour(nowIso: string): string {
    return nowIso.slice(0, 13);
}

/** Whole hours from `from` to `to` (`YYYY-MM-DDTHH`), or NaN when either does not parse. */
function hoursFrom(from: string, to: string): number {
    return (Date.parse(`${to}:00:00.000Z`) - Date.parse(`${from}:00:00.000Z`)) / 3_600_000;
}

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

/**
 * Everything the result depends on except the clock. The clock enters by the hour, kept beside the key (see
 * `classifyThreadCached`): age windows are whole days, so a classification is at most an hour stale unless a caller allows more.
 */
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
    ].join("\u0001");
}

/**
 * The thread's classification, from the cache when nothing it depends on has changed. `staleHours` (default 0) lets an answer
 * computed up to that many hours earlier stand when the clock is the only thing that moved; never one from a later hour.
 */
export function classifyThreadCached(a: CachedClassifyArgs, staleHours = 0): SmartClassification {
    let ns = caches.get(a.ns);
    if (!ns) {
        ns = new Map();
        caches.set(a.ns, ns);
    }
    const sig = classificationKey(a);
    const hour = clockHour(a.nowIso);
    const hit = ns.get(a.thread.thread_id);
    if (hit && hit.sig === sig) {
        if (hit.hour === hour) return hit.smart;
        const age = hoursFrom(hit.hour, hour);
        if (age > 0 && age <= staleHours) return hit.smart;
    }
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
    if (ns.size >= MAX_PER_NAMESPACE && !ns.has(a.thread.thread_id)) ns.clear();
    ns.set(a.thread.thread_id, { sig, hour, smart });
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

/** Drop the cached classifications of these threads only: recomputing a whole mailbox takes 10–20 s of Core's loop. */
export function forgetThreadClassifications(ns: string, threadIds: Iterable<string>): void {
    const held = caches.get(ns);
    if (!held) return;
    for (const id of threadIds) held.delete(id);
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
    listRecipientsOfMessagesFrom(address: string, isOwner: (fromAddr: string) => boolean): string[];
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
export interface ClassifyInboxOpts {
    ns: string;
    threads: InboxThreadRow[];
    myAddress: string;
    nowIso: string;
    followUpAfterDays?: number;
    /** Hours old an answer may be when only the clock moved (default REQUEST_STALE_HOURS; the warm-up passes 0). */
    staleHours?: number;
}

interface PassInputs {
    latestByThread: Map<string, string>;
    aiCaches: Map<string, EmailAiCacheRow>;
    correspondents: ReturnType<typeof knownCorrespondents>;
    opinions: Map<string, boolean>;
}

/**
 * The store reads every thread of a pass shares, one per step: on a whole mailbox each is a query over every thread
 * (0.1–0.6 s on 5,364), so the async pass lets the event loop run between them.
 */
function* passInputs(h: InboxClassifyStore, o: ClassifyInboxOpts): Generator<void, PassInputs, void> {
    const ids = o.threads.map((t) => t.thread_id);
    const latestByThread = h.mapLatestMessageIdsForThreads(ids);
    yield;
    const aiCaches = h.getEmailAiCaches([...new Set(latestByThread.values())]);
    yield;
    const correspondents = knownCorrespondents(h, o.ns, o.myAddress);
    yield;
    const opinions = aiOpinionsFor(h, ids);
    return { latestByThread, aiCaches, correspondents, opinions };
}

function drain<T>(g: Generator<void, T, void>): T {
    for (;;) {
        const r = g.next();
        if (r.done) return r.value;
    }
}

const tick = () => new Promise<void>((resolve) => setImmediate(resolve));
const CLASSIFICATION_SLICE_MS = 25;

/** One classification pass over prepared inputs: one step per thread (true when it read messages). */
function classifyPass(h: InboxClassifyStore, o: ClassifyInboxOpts, inputs: PassInputs) {
    const { latestByThread, aiCaches, correspondents, opinions } = inputs;
    const byThread = new Map<string, SmartClassification>();
    const staleHours = o.staleHours ?? REQUEST_STALE_HOURS;
    const step = (t: InboxThreadRow): boolean => {
        const messageId = latestByThread.get(t.thread_id);
        const cache = messageId ? aiCaches.get(messageId) : undefined;
        let read = false;
        byThread.set(
            t.thread_id,
            classifyThreadCached(
                {
                    ns: o.ns,
                    thread: t,
                    loadMessages: () => {
                        read = true;
                        return h.listThreadMessagesLite(t.thread_id);
                    },
                    myAddress: o.myAddress,
                    nowIso: o.nowIso,
                    correspondents,
                    aiNeedsReply: opinions.get(t.thread_id) ?? null,
                    cachedUrgency: cache?.urgency ?? null,
                    ...(o.followUpAfterDays !== undefined ? { followUpAfterDays: o.followUpAfterDays } : {}),
                },
                staleHours,
            ),
        );
        return read;
    };
    const view: ClassifiedInbox = { byThread, latestByThread, aiCaches };
    return { step, view };
}

export function classifyInbox(h: InboxClassifyStore, o: ClassifyInboxOpts): ClassifiedInbox {
    const pass = classifyPass(h, o, drain(passInputs(h, o)));
    for (const t of o.threads) pass.step(t);
    return pass.view;
}

/**
 * Classify an inbox while serving other requests between synchronous store reads and short slices of thread work.
 * The time limit lets slow reads yield even when fewer than `yieldEvery` cache misses have been computed.
 */
export async function classifyInboxAsync(
    h: InboxClassifyStore,
    o: ClassifyInboxOpts & { yieldEvery?: number },
): Promise<ClassifiedInbox> {
    const inputs = passInputs(h, o);
    let prepared: IteratorResult<void, PassInputs>;
    while (!(prepared = inputs.next()).done) await tick();
    const pass = classifyPass(h, o, prepared.value);
    const every = Math.max(1, o.yieldEvery ?? 50);
    let computed = 0;
    let deadline = performance.now() + CLASSIFICATION_SLICE_MS;
    for (const t of o.threads) {
        if (pass.step(t)) computed++;
        if (computed >= every || performance.now() >= deadline) {
            await tick();
            computed = 0;
            deadline = performance.now() + CLASSIFICATION_SLICE_MS;
        }
    }
    return pass.view;
}

/**
 * Fill the cache for a whole mailbox in the background. `chunk` bounds the store queries, and each batch yields while classifying.
 * Run after a sync and at boot. Resolves with the number of classifications held.
 */
export async function warmSmartCache(
    h: InboxClassifyStore & { listInboxThreads(limit?: number): InboxThreadRow[] },
    o: { ns: string; myAddress: string; chunk?: number; nowIso?: string },
): Promise<number> {
    if (o.myAddress === "") return 0;
    const chunk = Math.max(1, o.chunk ?? 200);
    const nowIso = o.nowIso ?? new Date().toISOString();
    const threads = h.listInboxThreads(WHOLE_INBOX);
    for (let i = 0; i < threads.length; i += chunk) {
        // Strict about the clock: this is what keeps the answers requests may reuse for a few hours fresh.
        await classifyInboxAsync(h, { ns: o.ns, threads: threads.slice(i, i + chunk), myAddress: o.myAddress, nowIso, staleHours: 0 });
        await tick();
    }
    return cachedClassifications(o.ns);
}
