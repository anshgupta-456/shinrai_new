/**
 * backfill.ts — bring a Gmail mailbox's older mail into the store, a few threads per tick, until the window is covered.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Why: the first sync keeps only the 25 newest threads (5 with bodies) and the delta sync only follows new mail, so
 * everything older stayed out of the inbox, the Brain and the Assistant. This walks the last N days page by page.
 *
 * The state lives inside the account's `sync_state` JSON (`backfill`), so a restart resumes where it stopped. The walk
 * is deliberately slow (a few full-thread fetches per tick): Gmail rate limits answered 429 before, and new mail must
 * keep arriving first. This file is pure — the Gmail calls and the store are injected — so the paging and the
 * resume-after-failure behaviour are testable without a network.
 */

export interface BackfillState {
    /** The window this walk covers; a change restarts the walk. */
    days: number;
    /** Gmail's token for the NEXT page; absent once the last page was listed. */
    page_token?: string;
    /** Thread ids of the page being worked through, not yet stored. */
    ids?: string[];
    /** True once the last page has been listed (page_token is then absent). */
    listed_all?: boolean;
    done?: boolean;
    /** Running totals, for the log and for an operator reading the state. */
    stored?: number;
    skipped?: number;
    started_at?: string;
    finished_at?: string;
}

export interface BackfillDeps {
    /** One page of thread ids inside the window, newest first. */
    listPage(pageToken?: string): Promise<{ ids: string[]; next?: string }>;
    /** The store already holds this thread's bodies (the first sync or the delta stored it). */
    hasBodies(threadId: string): boolean;
    /** Fetch the full thread and store it. Resolves "gone" for a thread deleted for good (HTTP 404). */
    fetchAndStore(threadId: string): Promise<"stored" | "gone">;
    now(): string;
    /** True once this call has used its time budget: stop fetching, keep the place. Optional (tests may omit it). */
    shouldStop?(): boolean;
    /** Wait between two full-thread fetches (a steady pace stays under Gmail's quota where bursts do not). Optional. */
    pause?(): Promise<void>;
}

export interface BackfillResult {
    state: BackfillState;
    /** Threads stored this call. */
    stored: number;
    /** Set when a call failed: the state is still valid, the next tick retries from the same thread. */
    error?: Error;
}

export function freshBackfill(days: number, now: string): BackfillState {
    return { days, ids: [], listed_all: false, done: false, stored: 0, skipped: 0, started_at: now };
}

/**
 * Work on the backfill for at most `perTick` stored threads. Never throws: a failure is returned with the state
 * (the failing thread stays first in the queue) so the caller can persist progress and log it.
 */
export async function backfillStep(
    previous: BackfillState | undefined,
    days: number,
    deps: BackfillDeps,
    perTick: number,
): Promise<BackfillResult> {
    // A new window (the setting was changed) starts over; stored threads are skipped by hasBodies, so this is cheap.
    let s: BackfillState = previous && previous.days === days ? { ...previous } : freshBackfill(days, deps.now());
    if (s.done) return { state: s, stored: 0 };

    let ids = [...(s.ids ?? [])];
    let stored = 0;
    let error: Error | undefined;
    // A page full of threads we already hold costs no fetches, so the budget counts fetches, not threads looked at.
    // The loop count only protects against a listing that never ends.
    for (let guard = 0; guard < 10_000 && stored < perTick; guard++) {
        if (deps.shouldStop?.()) break;
        if (ids.length === 0) {
            if (s.listed_all) {
                s.done = true;
                s.finished_at = deps.now();
                break;
            }
            try {
                const page = await deps.listPage(s.page_token);
                ids = page.ids;
                s.page_token = page.next;
                if (!page.next) s.listed_all = true;
            } catch (err) {
                error = err as Error;
                break;
            }
            continue;
        }
        const id = ids[0]!;
        if (deps.hasBodies(id)) {
            ids.shift();
            s.skipped = (s.skipped ?? 0) + 1;
            continue;
        }
        try {
            const outcome = await deps.fetchAndStore(id);
            ids.shift();
            if (outcome === "stored") {
                stored += 1;
                s.stored = (s.stored ?? 0) + 1;
                if (stored < perTick) await deps.pause?.();
            } else {
                s.skipped = (s.skipped ?? 0) + 1;
            }
        } catch (err) {
            error = err as Error;
            break;
        }
    }
    s.ids = ids;
    return { state: s, stored, ...(error ? { error } : {}) };
}

/**
 * Run `fn`; when it fails with a rate-limit error (`rateLimited` set, see gmail.ts), wait and try again — up to
 * `delaysMs.length` more times — instead of ending the whole tick on one burst. Any other error goes straight out.
 */
export async function withRateLimitRetry<T>(
    fn: () => Promise<T>,
    opts: { delaysMs?: number[]; sleep?: (ms: number) => Promise<void> } = {},
): Promise<T> {
    const delays = opts.delaysMs ?? [4_000, 15_000, 40_000];
    const sleep = opts.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
    for (let attempt = 0; ; attempt++) {
        try {
            return await fn();
        } catch (err) {
            if (!(err as { rateLimited?: boolean }).rateLimited || attempt >= delays.length) throw err;
            await sleep(delays[attempt]!);
        }
    }
}

/**
 * `SHINRAI_BACKFILL_DAYS` (default 90; 0 turns it off), `SHINRAI_BACKFILL_PER_TICK` (default 300, a ceiling) and
 * `SHINRAI_BACKFILL_BUDGET_S` (default 120: stop fetching after this long, whatever the count) and
 * `SHINRAI_BACKFILL_PAUSE_MS` (default 1000: the wait between two full-thread fetches, the pace that stays under a
 * new project's Gmail quota).
 */
export function backfillSettings(env: NodeJS.ProcessEnv = process.env): { days: number; perTick: number; budgetMs: number; pauseMs: number } {
    const days = env.SHINRAI_BACKFILL_DAYS === undefined ? 90 : Math.max(0, Math.floor(Number(env.SHINRAI_BACKFILL_DAYS)) || 0);
    const perTick = Math.max(1, Math.floor(Number(env.SHINRAI_BACKFILL_PER_TICK)) || 300);
    const budgetMs = Math.max(5, Math.floor(Number(env.SHINRAI_BACKFILL_BUDGET_S)) || 120) * 1000;
    // A new Google Cloud project has small Gmail quotas: bursts of ~3 fetches a second hit them, ~1 a second did not.
    const pauseMs = env.SHINRAI_BACKFILL_PAUSE_MS === undefined ? 1000 : Math.max(0, Math.floor(Number(env.SHINRAI_BACKFILL_PAUSE_MS)) || 0);
    return { days, perTick, budgetMs, pauseMs };
}
