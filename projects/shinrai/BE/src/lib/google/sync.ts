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
import { listAllGoogleAccountNamespaces, listAllImapAccountNamespaces } from "../nsDb.ts";
import { openCredentialStore, openMirrorStore } from "../localFirst/index.ts";
import type { Product } from "../product.ts";
import { agentParallelism, runBounded } from "../agentParallelism.ts";
import { getGoogleAccessToken, GoogleNotConnectedError } from "./client.ts";
import * as gmail from "./gmail.ts";
import * as gcal from "./calendar.ts";
import { triageInboxOnce } from "./triage.ts";
import { syncImapInboxOnce } from "../imap/imapClient.ts";
import { mergeDrawingLabel, scanThreadForDrawings } from "../drawingEmailHook.ts";
import { catchUpEmailBrainIndex } from "./emailBrainIndex.ts";
import { autoDraftReplies } from "./replyDraft.ts";
import { ingestGmailAttachments } from "./emailAttachmentIngest.ts";
import { opineNeedsReply } from "./aiOpinion.ts";
import { forgetClassifications, warmSmartCache } from "./smartCache.ts";
import { noteCalendarSynced } from "./calendarFreshness.ts";
import { mailboxAddress } from "./mailbox.ts";
import { backfillSettings, backfillStep, withRateLimitRetry, type BackfillState } from "./backfill.ts";
import { splitAddressList } from "./mailSignals.ts";
import { importMeetTranscripts } from "./meetTranscripts.ts";
import { createInFlightGuard, createLimiter, DeadlineExceeded, withDeadline } from "./syncLimits.ts";
import type { ShinraiHandle } from "../../types/shinraiDb.d.ts";

/** Subset used by Gmail thread persist (Core Handle or local-first catalog). */
export type InboxWriteHandle = Pick<ShinraiHandle, "upsertInboxThread" | "upsertInboxMessage">;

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

/** Persist a full Gmail thread (text + HTML bodies) into the ns store. */
export function upsertThreadDetail(
    h: InboxWriteHandle,
    detail: gmail.InboxThreadDetail,
    ctx?: { tenantId: string; product: Product; accessToken?: string },
): void {
    const msgs = detail.messages;
    const last = msgs.at(-1);
    const drawingHint = ctx?.product === "factory" ? scanThreadForDrawings(detail) : null;
    const labels =
        ctx?.product === "factory"
            ? mergeDrawingLabel(detail.label_ids, drawingHint !== null)
            : detail.label_ids;
    h.upsertInboxThread({
        thread_id: detail.thread_id,
        account_id: ACCOUNT_ID,
        subject: detail.subject || msgs[0]?.subject || "(no subject)",
        snippet: (last?.body_text ?? "").slice(0, 200),
        participants: toJson([...new Set(msgs.map((m) => m.from).filter(Boolean))]),
        labels: toJson(labels),
        unread: detail.unread ? 1 : 0,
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
            void ingestGmailAttachments(ctx.tenantId, ctx.product, ctx.accessToken, detail);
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
            // every other thread (and the cursor) behind it.
            if ((err as { status?: number }).status === 404) {
                log(`${tenantId}/${product}: thread ${tid} is gone (404) — skipped`);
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
                    if ((err as { status?: number }).status === 404) return "gone";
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
    for (const threadId of queue) {
        if (Date.now() - started > budgetMs) break;
        try {
            const msgs = await withRateLimitRetry(() => gmail.getThreadHeaders(token, threadId));
            for (const m of msgs) h.setInboxMessageSignals(m.message_id, toJson(splitAddressList(m.cc)), JSON.stringify(m.signals));
            done += 1;
        } catch (err) {
            if ((err as { status?: number }).status === 404) {
                // Gone from Gmail: mark its messages read-as-nothing so the queue moves on.
                for (const m of h.listThreadMessagesLite(threadId)) if (m.headers === "") h.setInboxMessageSignals(m.message_id, m.cc_addrs, "{}");
                continue;
            }
            firstError = err as Error;
            break;
        }
        if (pauseMs > 0) await new Promise<void>((r) => setTimeout(r, pauseMs));
    }
    // What the classification depends on changed under the cached results.
    if (done > 0) forgetClassifications(`${tenantId}:${product}`);
    if (firstError && done === 0) throw firstError;
    return `headers +${done}${firstError ? ` · stopped: ${firstError.message.slice(0, 200)}` : ""}`;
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
                await guarded(`google:${label}`, () =>
                    runMailboxTick(
                        label,
                        {
                            sync: async () => {
                                const [r, cal] = await Promise.all([
                                    syncInboxOnce(ns.tenant_id, ns.product),
                                    syncCalendarOnce(ns.tenant_id, ns.product),
                                ]);
                                return `inbox ${r.mode} ${r.threads_synced} threads · calendar ${cal} events`;
                            },
                            backfill: async () => {
                                const parts = [await backfillInboxOnce(ns.tenant_id, ns.product)];
                                try {
                                    parts.push(await backfillSignalsOnce(ns.tenant_id, ns.product));
                                } catch (err) {
                                    parts.push(`headers paused: ${(err as Error).message?.slice(0, 160)}`);
                                }
                                // Google Meet's own transcripts of meetings that ended (paced inside: ~every 10 minutes).
                                if (ns.product === "corporate") {
                                    try {
                                        const { meetTranscriptWriter } = await import("../../routes/meetings.ts");
                                        await importMeetTranscripts(ns.tenant_id, ns.product, meetTranscriptWriter(ns.tenant_id, ns.product));
                                    } catch (err) {
                                        parts.push(`meet import skipped: ${(err as Error).message?.slice(0, 120)}`);
                                    }
                                }
                                return parts.filter(Boolean).join(" · ");
                            },
                            triage: () => modelTurn(() => triageAndOpine(ns.tenant_id, ns.product)),
                            // Whether or not this tick synced: threads an earlier Brain outage left unindexed get another try.
                            catchUp: () => catchUpEmailBrainIndex(ns.tenant_id, ns.product),
                            draft: () => modelTurn(() => autoDraftReplies(ns.tenant_id, ns.product)),
                            log,
                        },
                        {
                            triage: triageOn(),
                            failurePrefix: "sync failed",
                            isNotConnected: (err) => err instanceof GoogleNotConnectedError,
                        },
                    ),
                );
            });
            // On-prem IMAP namespaces (separate vault); fail-soft + triage like Gmail.
            await runBounded(listAllImapAccountNamespaces(), n, async (ns) => {
                const label = `${ns.tenant_id}/${ns.product}`;
                await guarded(`imap:${label}`, () =>
                    runMailboxTick(
                        label,
                        {
                            sync: async () => {
                                const r = await syncImapInboxOnce(ns.tenant_id, ns.product);
                                return `imap ${r.mode} ${r.messages_synced} messages`;
                            },
                            triage: () => modelTurn(() => triageAndOpine(ns.tenant_id, ns.product)),
                            catchUp: () => catchUpEmailBrainIndex(ns.tenant_id, ns.product),
                            draft: () => modelTurn(() => autoDraftReplies(ns.tenant_id, ns.product)),
                            log,
                        },
                        { triage: triageOn(), failurePrefix: "imap sync failed" },
                    ),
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
