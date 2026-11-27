/**
 * sync.ts — Gmail/Calendar → ns-gated read plane (P9·4 task 2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Replaces the per-request live proxy as the AGENT's data source: a jittered
 * poller pulls deltas into inbox_threads/inbox_messages/calendar_events, and
 * the read tools serve from the store. Quota doctrine (the 2026-06-11 429):
 * - steady state = history.list (2 units) + getProfile (1 unit) per cycle;
 * - thread bodies (format=full) fetched ONLY for changed threads, capped;
 * - bootstrap = metadata listing + bodies for the newest few threads only.
 * Fail-soft per namespace: one tenant's quota burn never stops another's sync.
 */
import { listAllGoogleAccountNamespaces, listAllImapAccountNamespaces, openNs } from "../nsDb.ts";
import { openCredentialStore, openMirrorStore } from "../localFirst/index.ts";
import type { Product } from "../product.ts";
import { agentParallelism, runBounded } from "../agentParallelism.ts";
import { getGoogleAccessToken, GoogleNotConnectedError } from "./client.ts";
import * as gmail from "./gmail.ts";
import * as gcal from "./calendar.ts";
import { triageInboxOnce } from "./triage.ts";
import { syncImapInboxOnce } from "../imap/imapClient.ts";
import { mergeDrawingLabel, recheckDrawingLabels, scanThreadForDrawings } from "../drawingEmailHook.ts";
import { catchUpEmailBrainIndex, emailThreadDocumentId } from "./emailBrainIndex.ts";
import { brainBaseUrl, deleteDocument, deleteDocumentConfirmed } from "../gbrainClient.ts";
import { autoDraftReplies } from "./replyDraft.ts";
import { ingestGmailAttachments } from "./emailAttachmentIngest.ts";
import { opineNeedsReply } from "./aiOpinion.ts";
import { forgetThreadClassifications, warmSmartCache } from "./smartCache.ts";
import { noteCalendarSynced } from "./calendarFreshness.ts";
import { mailboxAddress } from "./mailbox.ts";
import { backfillSettings, backfillStep, withRateLimitRetry, type BackfillState } from "./backfill.ts";
import { splitAddressList } from "./mailSignals.ts";
import { importMeetTranscripts } from "./meetTranscripts.ts";
import { createInFlightGuard, createLimiter, DeadlineExceeded, withDeadline } from "./syncLimits.ts";
import type { ShinraiHandle } from "../../types/shinraiDb.d.ts";

/** Subset used by Gmail thread persist (Core Handle or local-first catalog). */
export type InboxWriteHandle = Pick<
    ShinraiHandle,
    | "tenantId"
    | "product"
    | "upsertInboxThread"
    | "upsertInboxMessage"
    | "getInboxThread"
    | "deleteInboxThread"
    | "listThreadMessagesLite"
    | "rememberForgottenMessages"
>;

const ACCOUNT_ID = "google-primary";
const CAL_ID = "google-primary";
const BOOTSTRAP_FULL_THREADS = 5;
/**
 * Changed threads carried over to later ticks. Generous on purpose: after a gap (an expired Google login, a laptop asleep)
 * hundreds of threads change, and a thread dropped from this list is mail that never arrives.
 */
const MAX_PENDING_THREADS = 5000;

/**
 * How many changed threads one tick (about 3 minutes) fetches in full: SHINRAI_SYNC_THREADS_PER_TICK, default 100;
 * SHINRAI_SYNC_PAUSE_MS between two fetches, default 600 (about one full fetch a second, 10 quota units each — far under
 * Gmail's per-user limit, safe for a new project); SHINRAI_SYNC_BUDGET_S, default 160, so a tick ends before the next one
 * is due. Read when used.
 */
export function deltaSyncSettings(env: NodeJS.ProcessEnv = process.env): { perTick: number; pauseMs: number; budgetMs: number } {
    const perTick = Math.floor(Number(env.SHINRAI_SYNC_THREADS_PER_TICK));
    const pauseMs = Number(env.SHINRAI_SYNC_PAUSE_MS);
    const budgetS = Number(env.SHINRAI_SYNC_BUDGET_S);
    return {
        perTick: Number.isFinite(perTick) && perTick > 0 ? Math.min(perTick, 500) : 100,
        pauseMs: env.SHINRAI_SYNC_PAUSE_MS !== undefined && Number.isFinite(pauseMs) && pauseMs >= 0 ? pauseMs : 600,
        budgetMs: (Number.isFinite(budgetS) && budgetS > 0 ? budgetS : 160) * 1000,
    };
}

/**
 * Pure: the queue reordered so the threads Gmail lists as most recent come first, in Gmail's order; the others keep their
 * order after them. The history names changed threads oldest change first, so a long backlog put today's mail last.
 */
export function newestFirst(queue: readonly string[], recentFirst: readonly string[]): string[] {
    const rank = new Map(recentFirst.map((id, i) => [id, i] as const));
    const known = queue.filter((id) => rank.has(id)).sort((a, b) => rank.get(a)! - rank.get(b)!);
    return [...known, ...queue.filter((id) => !rank.has(id))];
}

function log(msg: string): void {
    // eslint-disable-next-line no-console
    console.log(`[sync] ${msg}`);
}

function toJson(v: unknown): string {
    return JSON.stringify(v ?? []);
}

/**
 * Pure: the messages of a full Gmail thread that belong in the inbox store — none in Spam or Trash — or [] when the thread is not
 * the inbox's: no INBOX message is left (archived, trashed, or nothing but spam), and it is not a conversation only the owner has
 * written in so far. That one (sent, no answer yet) is what Waiting On and the follow-up nudge are for, and an outsider cannot
 * make one: Gmail itself sets SENT and DRAFT. The history names every changed thread whatever the change, so this is what keeps a
 * spam delivery or a trashed thread out of the Inbox, the Brain and Files (an outsider's spam must not reach the Brain).
 */
export function inboxMessagesOf<M extends Pick<gmail.InboxMessage, "label_ids">>(detail: { messages: M[] }): M[] {
    const kept = detail.messages.filter((m) => !gmail.inSpamOrTrash(m));
    const has = (m: M, label: string) => (m.label_ids ?? []).includes(label);
    const ownerOnly = kept.some((m) => has(m, "SENT")) && kept.every((m) => has(m, "SENT") || has(m, "DRAFT"));
    return kept.some((m) => has(m, "INBOX")) || ownerOnly ? kept : [];
}

/** Forgotten threads' Brain deletes retried per mailbox per tick (retryBrainForgets). */
const FORGET_RETRY_BATCH = 25;

/** How long a forgotten thread's Brain document waits for its next delete after `tries` failed ones: a minute, doubling, at most an hour. */
export function forgetRetryDelayMs(tries: number): number {
    return Math.min(60, 2 ** Math.min(Math.max(0, tries), 6)) * 60_000;
}

/** Delete one forgotten thread's Brain document: its tombstone is cleared once the Brain confirms, else the try is counted. Never throws. */
async function confirmForget(
    store: Pick<ShinraiHandle, "clearBrainForget" | "noteBrainForgetFailed">,
    ns: { tenantId: string; product: Product },
    documentId: string,
    tries: number,
): Promise<boolean> {
    const gone = await deleteDocumentConfirmed(ns.tenantId, ns.product, documentId);
    try {
        if (gone) store.clearBrainForget(documentId);
        else store.noteBrainForgetFailed(documentId, new Date(Date.now() + forgetRetryDelayMs(tries + 1)).toISOString());
    } catch (err) {
        log(`${ns.tenantId}/${ns.product}: Brain forget not recorded (isolated): ${(err as Error).message?.slice(0, 200)}`);
    }
    return gone;
}

/**
 * Forget a thread the inbox no longer holds: its rows and its Brain mark (deleteInboxThread), and its Brain document, so neither
 * the Inbox nor the Assistant serves it again. The documents its attachments became stay in Files. A thread the store does not
 * hold costs nothing (the history also names spam that was never stored). The rows and the mark were all that remembered the
 * document, so a delete the Brain missed (down, refusing) left it retrievable and citable for good: a tombstone is written before
 * they go, and cleared only when the Brain confirms; until then the sync poller tries again (retryBrainForgets).
 *
 * IMAP mail is keyed by its Message-ID, which the sender chooses and every co-recipient knows. Its ids are remembered first: a new
 * mail under one of them would otherwise take the forgotten message's key and thread id, and later real replies would join it
 * (imapClient.ts). Gmail's ids are Gmail's own, so a Gmail thread (the account the Gmail sync writes) needs no record.
 */
export function forgetInboxThread(
    h: Pick<ShinraiHandle, "getInboxThread" | "deleteInboxThread" | "listThreadMessagesLite" | "rememberForgottenMessages">,
    threadId: string,
    ns: { tenantId: string; product: Product },
): void {
    const thread = h.getInboxThread(threadId);
    if (thread === null) return;
    if (thread.account_id !== ACCOUNT_ID || threadId.startsWith("imap-")) {
        // Keys the sync made itself (imap-uid:, imap-dup:) are never a sender's Message-ID: mailparser hands those back in <>.
        h.rememberForgottenMessages(h.listThreadMessagesLite(threadId).map((m) => m.message_id).filter((id) => !id.startsWith("imap-")));
    }
    const documentId = emailThreadDocumentId(threadId);
    // No GBrain to confirm with: grounding is off, or local-first, where deleteDocument is the laptop's own index.
    const brain = brainBaseUrl(ns.product) === null ? null : openNs(ns.tenantId, ns.product);
    brain?.queueBrainForget(threadId, documentId, new Date(Date.now() + forgetRetryDelayMs(0)).toISOString());
    h.deleteInboxThread(threadId);
    if (brain === null) deleteDocument(ns.tenantId, ns.product, documentId);
    else void confirmForget(brain, ns, documentId, 0);
}

/**
 * Delete again the Brain documents of forgotten threads that the Brain has not confirmed gone (forgetInboxThread's tombstones),
 * the longest-waiting first, a few per tick. Stops at the first one not confirmed: the Brain is away, and the rest wait for their
 * own next try. Returns how many were confirmed; never throws.
 */
export async function retryBrainForgets(tenantId: string, product: Product, now: number = Date.now()): Promise<number> {
    if (brainBaseUrl(product) === null) return 0;
    let done = 0;
    try {
        const store = openNs(tenantId, product);
        for (const t of store.listBrainForgetsDue(new Date(now).toISOString(), FORGET_RETRY_BATCH)) {
            if (!(await confirmForget(store, { tenantId, product }, t.document_id, t.tries))) break;
            done += 1;
        }
    } catch (err) {
        log(`${tenantId}/${product}: Brain forget retry failed (isolated): ${(err as Error).message?.slice(0, 200)}`);
    }
    return done;
}

/**
 * The tick's Brain step: first what forgotten threads left behind, then the threads still to index. Never throws. The index
 * catch-up is started, not waited for: a backlog runs pass after pass at the Brain's speed (emailBrainIndex.ts), and a mailbox's
 * tick that waited for it would hold that mailbox's next mail sync ("the previous tick is still running — skipped").
 */
export async function catchUpBrain(tenantId: string, product: Product): Promise<void> {
    await retryBrainForgets(tenantId, product);
    void catchUpEmailBrainIndex(tenantId, product);
}

/** The Factory mailbox's own address ("" when it cannot be read): the drawing intake never counts the owner's own mail. */
function factoryMailboxOwner(tenantId: string): string {
    try {
        return mailboxAddress(openMirrorStore(tenantId, "factory"));
    } catch {
        return "";
    }
}

/** Persist a full Gmail thread (text + HTML bodies) into the ns store — only its inbox messages (inboxMessagesOf). */
export function upsertThreadDetail(
    h: InboxWriteHandle,
    detail: gmail.InboxThreadDetail,
    ctx?: { tenantId: string; product: Product; accessToken?: string },
): void {
    const msgs = inboxMessagesOf(detail);
    if (msgs.length === 0) {
        // Its Brain document goes too, ctx or not: the store's own namespace is the thread's.
        forgetInboxThread(h, detail.thread_id, ctx ?? { tenantId: h.tenantId, product: h.product });
        return;
    }
    // A stored message that has left (moved to Spam or Trash after it was stored): write the thread again without it. Clearing
    // the rows clears the Brain mark too, so the catch-up re-indexes the thread and that message's text leaves the Brain.
    const keep = new Set(msgs.map((m) => m.message_id));
    if (h.listThreadMessagesLite(detail.thread_id).some((m) => !keep.has(m.message_id))) h.deleteInboxThread(detail.thread_id);
    const inbox = { ...detail, messages: msgs };
    const last = msgs.at(-1);
    const drawingHint = ctx?.product === "factory" ? scanThreadForDrawings(inbox, factoryMailboxOwner(ctx.tenantId)) : null;
    // The newest kept message's labels: the thread's newest message may be the spam one that was left out.
    const threadLabels = last?.label_ids ?? detail.label_ids;
    const labels =
        ctx?.product === "factory"
            ? mergeDrawingLabel(threadLabels, drawingHint !== null)
            : threadLabels;
    h.upsertInboxThread({
        thread_id: detail.thread_id,
        account_id: ACCOUNT_ID,
        subject: msgs[0]?.subject || detail.subject || "(no subject)",
        snippet: (last?.body_text ?? "").slice(0, 200),
        participants: toJson([...new Set(msgs.map((m) => m.from).filter(Boolean))]),
        labels: toJson(labels),
        unread: msgs.some((m) => m.label_ids?.includes("UNREAD")) ? 1 : 0,
        message_count: msgs.length,
        last_message_at: last?.date ?? new Date(0).toISOString(),
    });
    if (drawingHint) {
        log(
            `factory drawing intake: ${detail.thread_id} partner=${drawingHint.partner_folder} files=${drawingHint.attachments.length}`,
        );
    }
    for (const m of msgs) {
        h.upsertInboxMessage({
            message_id: m.message_id,
            thread_id: detail.thread_id,
            from_addr: m.from,
            // One entry per address: a To line holds several, and the owner is not always the first.
            to_addrs: toJson(splitAddressList(m.to ?? "")),
            cc_addrs: toJson(splitAddressList(m.cc ?? "")),
            sent_at: m.date,
            snippet: m.body_text.slice(0, 200),
            body_text: m.body_text,
            body_html: m.body_html ?? "",
            // A full fetch knows the attachments: '[]' (none) is a fact, not "unknown", so the reader need not ask Gmail again.
            attachments: JSON.stringify(m.attachments ?? []),
            // ...and the headers that say whether a machine sent it ('{}' for a person's mail: known, nothing found).
            headers: JSON.stringify(m.signals ?? {}),
            // The message's own labels: SENT is what says the owner wrote it (correspondents.ts), not the From line.
            labels: toJson(m.label_ids ?? []),
        });
    }
    // Fire-and-forget: this thread is now pending for the Brain (its newest message moved), and the catch-up
    // indexes it — and whatever an earlier outage left behind — so the Assistant can retrieve and cite it. Never
    // awaited here: Brain indexing can take seconds and must not slow down (or fail) the sync loop; the catch-up
    // never throws, runs once per namespace at a time, and no-ops when grounding is off.
    if (ctx) {
        void catchUpEmailBrainIndex(ctx.tenantId, ctx.product);
        // Attachments only when the caller holds a token (the sync poller does): each one is a
        // Gmail API call, and this thread is already inside the poller's capped full-fetch set.
        if (ctx.accessToken) {
            void ingestGmailAttachments(ctx.tenantId, ctx.product, ctx.accessToken, inbox);
        }
    }
}

/** One inbox sync cycle for one namespace. Returns what happened (for logs/tests). */
export async function syncInboxOnce(
    tenantId: string,
    product: Product,
    opts?: { token?: string; env?: NodeJS.ProcessEnv },
): Promise<{ mode: "bootstrap" | "delta"; threads_synced: number; history_id: string }> {
    const token = opts?.token ?? (await getGoogleAccessToken(tenantId, product)).accessToken;
    const h = openMirrorStore(tenantId, product);
    const account = h.getEmailAccount(ACCOUNT_ID);
    const state = (() => {
        try {
            return JSON.parse(account?.sync_state || "{}") as {
                history_id?: string;
                pending_thread_ids?: string[];
                backfill?: BackfillState;
                left_mail_sweep?: LeftMailSweepState;
            };
        } catch {
            return {};
        }
    })();

    let mode: "bootstrap" | "delta" = "bootstrap";
    let queue: string[] = [];
    // The cursor expired (a long gap): the bootstrap below reads only the newest threads, so the older-mail walk is started
    // again — it fetches only threads the store does not have, and nothing from the gap is lost.
    let restartBackfill = false;
    // The cursor the next tick starts from. Delta: the one the history answer carried. Bootstrap: read BEFORE the
    // listing, so mail that arrives while we list is in the next delta rather than skipped. (It used to be read
    // after the thread fetches, and everything that arrived in between fell behind the cursor for good.)
    let nextHistoryId = "";

    if (state.history_id) {
        try {
            const delta = await gmail.listHistory(token, state.history_id);
            mode = "delta";
            nextHistoryId = delta.history_id;
            // Threads an earlier tick found changed but did not fetch come first; then this tick's, without repeats.
            queue = [...new Set([...(state.pending_thread_ids ?? []), ...delta.changed_thread_ids])];
        } catch (err) {
            if ((err as { code?: string }).code !== "HISTORY_EXPIRED") throw err;
            log(`${tenantId}/${product}: history cursor expired → full resync (and the older-mail walk again)`);
            restartBackfill = true;
        }
    }

    if (mode === "bootstrap") {
        nextHistoryId = (await gmail.getProfile(token)).history_id;
        const summaries = await gmail.listThreads(token, 25);
        for (const s of summaries) {
            // metadata-level upsert for every listed thread (cheap)
            h.upsertInboxThread({
                thread_id: s.thread_id,
                account_id: ACCOUNT_ID,
                subject: s.subject,
                snippet: s.snippet,
                participants: toJson(s.from ? [s.from] : []),
                labels: toJson(s.label_ids),
                unread: s.unread ? 1 : 0,
                last_message_at: s.date,
            });
        }
        queue = summaries.slice(0, BOOTSTRAP_FULL_THREADS).map((s) => s.thread_id);
    }

    const settings = deltaSyncSettings(opts?.env);
    // A backlog (more than a few changed threads): the most recent conversations first. One listing call (10 quota
    // units) orders it; if it fails the history's order is kept.
    if (mode === "delta" && queue.length > 20) {
        try {
            queue = newestFirst(queue, (await gmail.listThreadIdsPage(token, { days: 30, pageSize: 100 })).ids);
        } catch {
            /* keep the history's order */
        }
    }
    const batchSize = mode === "bootstrap" ? BOOTSTRAP_FULL_THREADS : settings.perTick;
    const started = Date.now();
    let processed = 0;
    let fetched = 0;
    let failure: unknown = null;
    for (const tid of queue.slice(0, batchSize)) {
        // A tick ends before the next one is due; what is left waits in the queue.
        if (processed > 0 && Date.now() - started > settings.budgetMs) break;
        if (processed > 0 && mode === "delta" && settings.pauseMs > 0) await new Promise<void>((r) => setTimeout(r, settings.pauseMs));
        let detail: gmail.InboxThreadDetail;
        try {
            detail = await withRateLimitRetry(() => gmail.getThread(token, tid));
        } catch (err) {
            // A thread deleted for good is still named by the history; it has nothing to sync, and it must not stop
            // every other thread (and the cursor) behind it. What the store holds of it goes (Gmail empties Spam and Trash
            // after 30 days): it is out of the inbox and the Brain, as an archived thread is.
            if ((err as { status?: number }).status === 404) {
                forgetInboxThread(h, tid, { tenantId, product });
                log(`${tenantId}/${product}: thread ${tid} is gone (404) — forgotten`);
                processed += 1;
                continue;
            }
            // Any other failure stops this tick. What was fetched stays fetched; the rest stays queued for the next tick
            // (the cursor may move on: every changed thread not yet fetched is in the queue).
            failure = err;
            break;
        }
        upsertThreadDetail(h, detail, { tenantId, product, accessToken: token });
        fetched += 1;
        processed += 1;
    }
    const pending = queue.slice(processed, processed + MAX_PENDING_THREADS);
    if (queue.length - processed > MAX_PENDING_THREADS) {
        // Past the cap: the older-mail walk recovers the new threads beyond it.
        log(`${tenantId}/${product}: ${queue.length - processed} changed threads waiting — more than the queue keeps; the older-mail walk will refill the rest`);
        restartBackfill = true;
    }

    h.upsertEmailAccount({
        account_id: ACCOUNT_ID,
        address: openCredentialStore(tenantId, product).getGoogleAccount()?.email ?? "",
        provider: "google",
        sync_state: JSON.stringify({
            history_id: nextHistoryId,
            ...(pending.length > 0 ? { pending_thread_ids: pending } : {}),
            // The older-mail walk lives in the same JSON: dropping it here would restart it every tick. After a gap that
            // lost the cursor (or overflowed the queue) it IS restarted, on purpose.
            ...(state.backfill && !restartBackfill ? { backfill: state.backfill } : {}),
            // The one-time pass over mail stored before Spam, Trash and archived threads were kept out (sweepLeftMailOnce): kept
            // whatever happened to the cursor, or it would start again every tick.
            ...(state.left_mail_sweep ? { left_mail_sweep: state.left_mail_sweep } : {}),
            synced_at: new Date().toISOString(),
        }),
    });
    if (failure !== null) throw failure;
    return { mode, threads_synced: fetched, history_id: nextHistoryId };
}

/**
 * Older mail: walk the last SHINRAI_BACKFILL_DAYS days (default 90, no cap on the number of threads) a few full
 * threads per tick, after the first sync has set the delta cursor. Returns the log fragment ("" when idle).
 * Throws only when the walk made no progress at all because Gmail refused (so the tick log shows why).
 */
export async function backfillInboxOnce(
    tenantId: string,
    product: Product,
    opts?: { token?: string; env?: NodeJS.ProcessEnv },
): Promise<string> {
    const { days, perTick, budgetMs, pauseMs } = backfillSettings(opts?.env);
    if (days === 0) return "";
    const h = openMirrorStore(tenantId, product);
    const account = h.getEmailAccount(ACCOUNT_ID);
    let state: { history_id?: string; backfill?: BackfillState; [k: string]: unknown };
    try {
        state = JSON.parse(account?.sync_state || "{}");
    } catch {
        return "";
    }
    // The first sync (and its cursor) comes first: this walk must never race it for the same threads.
    if (!state.history_id) return "";
    if (state.backfill?.done && state.backfill.days === days) return "";

    const token = opts?.token ?? (await getGoogleAccessToken(tenantId, product)).accessToken;
    const startedMs = Date.now();
    const result = await backfillStep(
        state.backfill,
        days,
        {
            listPage: (pageToken) => gmail.listThreadIdsPage(token, { days, pageToken }),
            hasBodies: (id) => h.listThreadMessages(id).length > 0,
            fetchAndStore: async (id) => {
                try {
                    const detail = await withRateLimitRetry(() => gmail.getThread(token, id));
                    upsertThreadDetail(h, detail, { tenantId, product, accessToken: token });
                    return "stored";
                } catch (err) {
                    if ((err as { status?: number }).status === 404) {
                        forgetInboxThread(h, id, { tenantId, product }); // deleted for good: nothing of it stays
                        return "gone";
                    }
                    throw err;
                }
            },
            now: () => new Date().toISOString(),
            shouldStop: () => Date.now() - startedMs > budgetMs,
            pause: () => (pauseMs > 0 ? new Promise<void>((r) => setTimeout(r, pauseMs)) : Promise.resolve()),
        },
        perTick,
    );
    // Re-read the row: the delta sync of this same tick rewrote sync_state, and only `backfill` is ours to change.
    let latest: Record<string, unknown> = {};
    try {
        latest = JSON.parse(h.getEmailAccount(ACCOUNT_ID)?.sync_state || "{}");
    } catch {
        /* keep {} */
    }
    h.upsertEmailAccount({
        account_id: ACCOUNT_ID,
        address: account?.address ?? "",
        provider: "google",
        sync_state: JSON.stringify({ ...latest, backfill: result.state }),
    });
    const s = result.state;
    const left = s.done ? "done" : `${(s.ids ?? []).length}${s.listed_all ? "" : "+"} queued`;
    if (result.error && result.stored === 0) throw result.error;
    return `backfill ${days}d: +${result.stored} (${s.stored ?? 0} stored, ${left})${result.error ? ` · stopped: ${result.error.message.slice(0, 300)}` : ""}`;
}

/**
 * Mail stored before Cc and the signal headers were kept: read just the headers (a metadata call, no bodies), a few threads
 * per tick, newest first, until none is left. Returns the log fragment ("" when there is nothing to do). Never throws for one
 * thread Gmail no longer has; throws only when it made no progress because Gmail refused.
 */
export async function backfillSignalsOnce(
    tenantId: string,
    product: Product,
    opts?: { token?: string; perTick?: number; pauseMs?: number; budgetMs?: number },
): Promise<string> {
    const h = openMirrorStore(tenantId, product);
    // ~5 metadata calls a second (10 quota units each): a fifth of Gmail's per-user limit, safe for a new project.
    const perTick = opts?.perTick ?? (Number(process.env.SHINRAI_HEADER_BACKFILL_PER_TICK) || 300);
    if (perTick <= 0) return "";
    const queue = h.listThreadsMissingSignals(perTick);
    if (queue.length === 0) return "";
    const token = opts?.token ?? (await getGoogleAccessToken(tenantId, product)).accessToken;
    const pauseMs = opts?.pauseMs ?? 200;
    const budgetMs = opts?.budgetMs ?? 90_000;
    const started = Date.now();
    let done = 0;
    let firstError: Error | null = null;
    const changed: string[] = [];
    for (const threadId of queue) {
        if (Date.now() - started > budgetMs) break;
        try {
            const msgs = await withRateLimitRetry(() => gmail.getThreadHeaders(token, threadId));
            for (const m of msgs) h.setInboxMessageSignals(m.message_id, toJson(splitAddressList(m.cc)), JSON.stringify(m.signals));
            // A stored message Gmail no longer lists in the thread (a draft that was sent under a new id) will never get
            // headers: read-as-nothing, or the thread is fetched again on every tick for good — 2026-11-26, two such threads,
            // "headers +2" every 3 minutes, each time dropping the whole mailbox's classifications.
            for (const m of h.listThreadMessagesLite(threadId)) if (m.headers === "") h.setInboxMessageSignals(m.message_id, m.cc_addrs, "{}");
            done += 1;
            changed.push(threadId);
        } catch (err) {
            if ((err as { status?: number }).status === 404) {
                // Gone from Gmail: mark its messages read-as-nothing so the queue moves on.
                for (const m of h.listThreadMessagesLite(threadId)) if (m.headers === "") h.setInboxMessageSignals(m.message_id, m.cc_addrs, "{}");
                changed.push(threadId);
                continue;
            }
            firstError = err as Error;
            break;
        }
        if (pauseMs > 0) await new Promise<void>((r) => setTimeout(r, pauseMs));
    }
    // What these threads' classifications depend on changed under the cached results; every other thread's still stands
    // (a change in who the owner writes to reaches them through the correspondents' version in the cache key).
    forgetThreadClassifications(`${tenantId}:${product}`, changed);
    if (firstError && done === 0) throw firstError;
    return `headers +${done}${firstError ? ` · stopped: ${firstError.message.slice(0, 200)}` : ""}`;
}

/** How far the one-time pass over mail stored before Spam, Trash and archived threads were kept out has got (sync_state). */
interface LeftMailSweepState {
    /** The last thread looked at: the pass walks the stored threads in thread-id order. */
    after?: string;
    done?: boolean;
}

/** Stored threads the left-mail pass looks at per tick (sweepLeftMailOnce). Most need no Gmail call. */
const LEFT_MAIL_SCAN = 200;

/**
 * Pure: what a stored Gmail thread's messages' stored labels (each message's `labels` JSON) say, by inboxMessagesOf's rule:
 * "keep" (all of it is the inbox's), "forget" (none of it is), or "fetch" when only Gmail can tell — a message stored before
 * message labels were kept ('[]', which is also how a message with no label at all is stored, so it is never read either way),
 * or a thread only some of which has left, whose rest is written again from Gmail's answer.
 */
export function storedThreadVerdict(messageLabels: readonly string[]): "keep" | "forget" | "fetch" {
    const msgs: Array<{ label_ids: string[] }> = [];
    for (const raw of messageLabels) {
        let labels: unknown;
        try {
            labels = JSON.parse(raw);
        } catch {
            return "fetch";
        }
        if (!Array.isArray(labels) || labels.length === 0 || !labels.every((l) => typeof l === "string")) return "fetch";
        msgs.push({ label_ids: labels });
    }
    // Nothing stored of it to judge (a summary row the older-mail walk fills in).
    if (msgs.length === 0) return "keep";
    const kept = inboxMessagesOf({ messages: msgs }).length;
    return kept === msgs.length ? "keep" : kept === 0 ? "forget" : "fetch";
}

/**
 * Mail stored before Spam, Trash and archived threads were kept out of the store (inboxMessagesOf): a one-time pass per Gmail
 * mailbox over the stored threads whose labels say they may have left the inbox, so they leave the Inbox and the Brain as a
 * thread that changes today does. Decided from the stored labels where they are known, with no Gmail call; otherwise the thread
 * is read again (a full fetch, at most `perTick` a tick — SHINRAI_LEFT_MAIL_SWEEP_PER_TICK, default 50, 0 turns the pass off —
 * paced) and stored by the same rule, and one Gmail no longer has is forgotten. Where it got to, and that it is done, live in the
 * account's sync_state (`left_mail_sweep`). Waits for the first sync, as the older-mail walk does. Returns the log fragment
 * ("" when there is nothing to do). Never throws: a refusal ends this tick's share, and the next tick starts again at that thread.
 */
export async function sweepLeftMailOnce(
    tenantId: string,
    product: Product,
    opts?: { token?: string; perTick?: number; pauseMs?: number; budgetMs?: number },
): Promise<string> {
    const envPerTick = Number(process.env.SHINRAI_LEFT_MAIL_SWEEP_PER_TICK);
    const perTick =
        opts?.perTick ??
        (process.env.SHINRAI_LEFT_MAIL_SWEEP_PER_TICK !== undefined && Number.isFinite(envPerTick) && envPerTick >= 0
            ? Math.floor(envPerTick)
            : 50);
    if (perTick <= 0) return "";
    const ns = { tenantId, product };
    try {
        const h = openMirrorStore(tenantId, product);
        const readState = (): Record<string, unknown> | null => {
            try {
                return JSON.parse(h.getEmailAccount(ACCOUNT_ID)?.sync_state || "{}") as Record<string, unknown>;
            } catch {
                return null;
            }
        };
        const state = readState();
        // The first sync (and its cursor) comes first: this pass must never race it for the same threads.
        if (state === null || !state.history_id) return "";
        const sweep = (state.left_mail_sweep ?? {}) as LeftMailSweepState;
        if (sweep.done) return "";
        let after = typeof sweep.after === "string" ? sweep.after : "";
        const ids = h.listThreadsMaybeOutsideInbox(after, LEFT_MAIL_SCAN);
        let complete = ids.length < LEFT_MAIL_SCAN;
        const pauseMs = opts?.pauseMs ?? 200;
        const budgetMs = opts?.budgetMs ?? 60_000;
        const started = Date.now();
        let token = opts?.token;
        let looked = 0;
        let fetched = 0;
        let forgotten = 0;
        let stopped: Error | null = null;
        for (const id of ids) {
            const verdict = storedThreadVerdict(h.listThreadMessagesLite(id).map((m) => m.labels));
            if (verdict === "fetch") {
                if (fetched >= perTick || Date.now() - started > budgetMs) {
                    complete = false;
                    break;
                }
                if (fetched > 0 && pauseMs > 0) await new Promise<void>((r) => setTimeout(r, pauseMs));
                try {
                    const t = token ?? (await getGoogleAccessToken(tenantId, product)).accessToken;
                    token = t;
                    const detail = await withRateLimitRetry(() => gmail.getThread(t, id));
                    // No token for attachments: what this thread carried was ingested when it was first stored.
                    upsertThreadDetail(h, detail, ns);
                    if (h.getInboxThread(id) === null) forgotten += 1;
                } catch (err) {
                    if ((err as { status?: number }).status !== 404) {
                        stopped = err as Error;
                        complete = false;
                        break;
                    }
                    forgetInboxThread(h, id, ns); // deleted for good: nothing of it stays
                    forgotten += 1;
                }
                fetched += 1;
            } else if (verdict === "forget") {
                forgetInboxThread(h, id, ns);
                forgotten += 1;
            }
            after = id;
            looked += 1;
        }
        // Re-read the row: the delta sync of this same tick rewrote sync_state, and only `left_mail_sweep` is ours to change.
        const latest = readState() ?? {};
        h.upsertEmailAccount({
            account_id: ACCOUNT_ID,
            address: h.getEmailAccount(ACCOUNT_ID)?.address ?? "",
            provider: "google",
            sync_state: JSON.stringify({ ...latest, left_mail_sweep: complete ? { after, done: true } : { after } }),
        });
        if (looked === 0 && stopped === null) return "";
        return `left mail ${forgotten} out of ${looked} looked at${complete ? " (done)" : ""}${stopped ? ` · stopped: ${(stopped.message ?? "").slice(0, 200)}` : ""}`;
    } catch (err) {
        return `left-mail pass paused: ${(err as Error).message?.slice(0, 160)}`;
    }
}

/** One calendar sync cycle (windowed snapshot — Google is the source of truth). */
export async function syncCalendarOnce(
    tenantId: string,
    product: Product,
    opts?: { token?: string },
): Promise<number> {
    const token = opts?.token ?? (await getGoogleAccessToken(tenantId, product)).accessToken;
    const h = openMirrorStore(tenantId, product);
    h.upsertCalendarCal({ cal_id: CAL_ID, title: "Google primary", source: "google" });
    const now = Date.now();
    const from = new Date(now - 7 * 86400e3).toISOString();
    const to = new Date(now + 60 * 86400e3).toISOString();
    const events = await gcal.listEvents(token, from, to);
    for (const ev of events) {
        if (!ev.starts_at || !ev.ends_at) continue;
        h.upsertCalendarEvent({
            event_id: ev.event_id,
            cal_id: CAL_ID,
            uid: ev.event_id,
            title: ev.title,
            starts_at: ev.starts_at,
            ends_at: ev.ends_at,
            location: ev.location,
            origin: "google",
            meta: toJson({
                status: ev.status,
                attendees: ev.attendees,
                description: ev.description,
                meet_url: ev.meet_url || undefined,
            }),
        });
    }
    noteCalendarSynced(tenantId, product);
    return events.length;
}

/** The three steps of one tick for one mailbox. Injected so their order and isolation are testable. */
export interface MailboxTickSteps {
    /** Pull the delta into the store; resolves to the log line, throws when the sync failed. */
    sync(): Promise<string>;
    triage(): Promise<{ triaged: number; suggested: number }>;
    catchUp(): Promise<unknown>;
    /** Older-mail walk (backfill.ts), after the sync so the delta cursor exists; resolves to a log fragment. */
    backfill?(): Promise<string>;
    /** Background reply drafts (replyDraft.ts autoDraftReplies); last, so the Brain already holds the newest mail. */
    draft?(): Promise<{ drafted: number }>;
    log(msg: string): void;
}

/**
 * One tick for one mailbox: sync, then triage, then the Brain catch-up, then background reply drafts. Each step is
 * isolated from the others, and the tick never throws.
 *
 * Triage and the catch-up read the STORE, not this tick's delta, so they run whether or not the sync succeeded:
 * triage used to run only after a successful sync, and while a mailbox's server was unreachable (the VPN, DNS, the
 * server itself) the mail synced before the outage was never triaged.
 */
export async function runMailboxTick(
    label: string,
    steps: MailboxTickSteps,
    opts: { triage: boolean; failurePrefix: string; isNotConnected?: (err: unknown) => boolean },
): Promise<void> {
    let synced: string | null = null;
    try {
        synced = await steps.sync();
    } catch (err) {
        if (opts.isNotConnected?.(err)) return;
        // fail-soft + quota-aware: 429s just wait for the next jittered tick
        steps.log(`${label}: ${opts.failurePrefix} (isolated): ${(err as Error).message?.slice(0, 200)}`);
    }
    let tri = "";
    if (steps.backfill) {
        try {
            const b = await steps.backfill();
            if (b) tri += ` · ${b}`;
        } catch (err) {
            steps.log(`${label}: backfill paused (isolated): ${(err as Error).message?.slice(0, 200)}`);
        }
    }
    if (opts.triage) {
        try {
            const tr = await steps.triage();
            if (tr.triaged > 0) tri = ` · triaged ${tr.triaged}`;
            if (tr.suggested > 0) tri += ` · suggested ${tr.suggested}`;
        } catch (err) {
            // A model outage: these messages are retried next tick (nothing was cached for them).
            steps.log(`${label}: triage skipped (isolated): ${(err as Error).message?.slice(0, 200)}`);
        }
    }
    try {
        await steps.catchUp();
    } catch (err) {
        steps.log(`${label}: brain catch-up failed (isolated): ${(err as Error).message?.slice(0, 200)}`);
    }
    if (steps.draft) {
        try {
            const d = await steps.draft();
            if (d.drafted > 0) tri += ` · drafted ${d.drafted}`;
        } catch (err) {
            steps.log(`${label}: reply drafting skipped (isolated): ${(err as Error).message?.slice(0, 200)}`);
        }
    }
    if (synced !== null) steps.log(`${label}: ${synced}${tri}`);
    else if (tri) steps.log(`${label}: from the store${tri}`);
}

/**
 * The Factory drawing labels written under an older rule are looked at again once per process, so a rule change reaches the
 * threads already stored (drawingEmailHook.ts recheckDrawingLabels), whether or not the mailbox's Google login is current.
 */
const drawingLabelsRechecked = new Set<string>();
function recheckDrawingLabelsOnce(tenantId: string, label: string): void {
    if (drawingLabelsRechecked.has(tenantId)) return;
    drawingLabelsRechecked.add(tenantId);
    try {
        const h = openMirrorStore(tenantId, "factory");
        const dropped = recheckDrawingLabels(h, mailboxAddress(h));
        if (dropped > 0) log(`${label}: ${dropped} thread(s) are no longer drawing candidates (drawing rule)`);
    } catch (err) {
        log(`${label}: drawing label recheck failed (isolated): ${(err as Error).message?.slice(0, 200)}`);
    }
}

const triageOn = () => process.env.SHINRAI_TRIAGE_ENABLED !== "0";

/**
 * One model slot per mailbox per tick: triage the newest mail, then put the model's yes/no to the few threads the rules
 * could not place (aiOpinion.ts). The opinion pass never throws and never delays triage's result.
 */
async function triageAndOpine(tenantId: string, product: Product) {
    const triaged = await triageInboxOnce(tenantId, product);
    await opineNeedsReply(tenantId, product);
    await warmMailbox(tenantId, product);
    return triaged;
}

/**
 * Classify the whole mailbox ahead of the next page load (smartCache.ts), in small chunks that let requests through. Cheap when
 * little changed: only threads the sync touched are recomputed. Never throws.
 */
export async function warmMailbox(tenantId: string, product: Product): Promise<void> {
    try {
        const h = openMirrorStore(tenantId, product);
        const started = Date.now();
        const held = await warmSmartCache(h, { ns: `${tenantId}:${product}`, myAddress: mailboxAddress(h), chunk: 100 });
        const took = Date.now() - started;
        if (took > 1500) log(`${tenantId}/${product}: inbox classification warmed (${held} threads, ${took} ms)`);
    } catch (err) {
        log(`${tenantId}/${product}: inbox warm-up skipped (isolated): ${(err as Error).message?.slice(0, 160)}`);
    }
}

/** Runs a model call when one of the few model slots is free (startSyncLoop's limiter). */
export type ModelTurn = <T>(fn: () => Promise<T>) => Promise<T>;

/**
 * What one poller tick does for one Gmail mailbox (startSyncLoop). Built here rather than inline so a test runs exactly what the
 * poller runs: its Brain step must retry the deletes the Brain did not confirm (catchUpBrain), not only index what is pending.
 */
export function gmailMailboxSteps(tenantId: string, product: Product, modelTurn: ModelTurn): MailboxTickSteps {
    return {
        sync: async () => {
            const [r, cal] = await Promise.all([syncInboxOnce(tenantId, product), syncCalendarOnce(tenantId, product)]);
            return `inbox ${r.mode} ${r.threads_synced} threads · calendar ${cal} events`;
        },
        backfill: async () => {
            const parts = [await backfillInboxOnce(tenantId, product)];
            try {
                parts.push(await backfillSignalsOnce(tenantId, product));
            } catch (err) {
                parts.push(`headers paused: ${(err as Error).message?.slice(0, 160)}`);
            }
            // Mail stored before Spam, Trash and archived threads were kept out leaves the Inbox and the Brain (once; never throws).
            parts.push(await sweepLeftMailOnce(tenantId, product));
            // Google Meet's own transcripts of meetings that ended (paced inside: ~every 10 minutes).
            if (product === "corporate") {
                try {
                    const { meetTranscriptWriter } = await import("../../routes/meetings.ts");
                    await importMeetTranscripts(tenantId, product, meetTranscriptWriter(tenantId, product));
                } catch (err) {
                    parts.push(`meet import skipped: ${(err as Error).message?.slice(0, 120)}`);
                }
            }
            return parts.filter(Boolean).join(" · ");
        },
        triage: () => modelTurn(() => triageAndOpine(tenantId, product)),
        // Whether or not this tick synced: threads an earlier Brain outage left unindexed get another try, and so do the deletes the
        // Brain did not confirm for threads the inbox forgot.
        catchUp: () => catchUpBrain(tenantId, product),
        draft: () => modelTurn(() => autoDraftReplies(tenantId, product)),
        log,
    };
}

/** What one poller tick does for one on-prem IMAP mailbox (separate vault): the same, without the calendar and the older-mail walk. */
export function imapMailboxSteps(tenantId: string, product: Product, modelTurn: ModelTurn): MailboxTickSteps {
    return {
        sync: async () => {
            const r = await syncImapInboxOnce(tenantId, product);
            return `imap ${r.mode} ${r.messages_synced} messages`;
        },
        triage: () => modelTurn(() => triageAndOpine(tenantId, product)),
        catchUp: () => catchUpBrain(tenantId, product),
        draft: () => modelTurn(() => autoDraftReplies(tenantId, product)),
        log,
    };
}

let loopStarted = false;

/** Boot-time poller: every connected Google namespace, jittered, fail-soft. */
export function startSyncLoop(): void {
    if (loopStarted) return;
    loopStarted = true;
    if (process.env.SHINRAI_SYNC_ENABLED !== "1") {
        log("disabled (SHINRAI_SYNC_ENABLED != 1)");
        return;
    }
    const baseS = Math.max(60, Number(process.env.SHINRAI_SYNC_INTERVAL_S) || 180);
    // Many mailboxes, connected for ever: (1) a mailbox that hangs is let go after a deadline and not started twice, (2) triage and reply
    // drafts all use the one model, so only a few mailboxes use it at a time, (3) the loop is rescheduled even if a tick throws.
    const deadlineMs = (Number(process.env.SHINRAI_SYNC_MAILBOX_DEADLINE_S) || 600) * 1000;
    const modelTurn = createLimiter(Number(process.env.SHINRAI_SYNC_MODEL_PARALLEL) || 2);
    const inFlight = createInFlightGuard();
    const guarded = async (key: string, run: () => Promise<void>): Promise<void> => {
        if (!inFlight.begin(key)) {
            log(`${key}: the previous tick is still running — skipped this round`);
            return;
        }
        const work = run().finally(() => inFlight.end(key));
        try {
            await withDeadline(work, deadlineMs, key);
        } catch (err) {
            if (!(err instanceof DeadlineExceeded)) throw err;
            log(`${err.message} — moving on; it is not started again until it finishes`);
        }
    };
    const tick = async () => {
        try {
            const n = agentParallelism();
            await runBounded(listAllGoogleAccountNamespaces(), n, async (ns) => {
                const label = `${ns.tenant_id}/${ns.product}`;
                if (ns.product === "factory") recheckDrawingLabelsOnce(ns.tenant_id, label);
                await guarded(`google:${label}`, () =>
                    runMailboxTick(label, gmailMailboxSteps(ns.tenant_id, ns.product, modelTurn), {
                        triage: triageOn(),
                        failurePrefix: "sync failed",
                        isNotConnected: (err) => err instanceof GoogleNotConnectedError,
                    }),
                );
            });
            // On-prem IMAP namespaces (separate vault); fail-soft + triage like Gmail.
            await runBounded(listAllImapAccountNamespaces(), n, async (ns) => {
                const label = `${ns.tenant_id}/${ns.product}`;
                await guarded(`imap:${label}`, () =>
                    runMailboxTick(label, imapMailboxSteps(ns.tenant_id, ns.product, modelTurn), {
                        triage: triageOn(),
                        failurePrefix: "imap sync failed",
                    }),
                );
            });
        } catch (err) {
            // never let one bad tick end the loop: it would stop syncing every mailbox until the next restart
            log(`tick failed (isolated): ${(err as Error).message?.slice(0, 200)}`);
        } finally {
            const jitter = baseS * (0.8 + Math.random() * 0.4);
            timer = setTimeout(() => void tick(), jitter * 1000);
            timer.unref?.();
        }
    };
    let timer = setTimeout(() => void tick(), 5_000);
    timer.unref?.();
    log(`enabled — interval ~${baseS}s (jittered)`);
}
