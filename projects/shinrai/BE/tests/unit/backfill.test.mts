import assert from "node:assert/strict";
import { test } from "node:test";
import { backfillSettings, backfillStep, freshBackfill, withRateLimitRetry, type BackfillDeps } from "../../src/lib/google/backfill.ts";
import { gmailReason, isRateLimited } from "../../src/lib/google/gmail.ts";

/** A mailbox of `n` threads t1..tn (newest first), listed `pageSize` at a time, with a log of every call. */
function mailbox(n: number, pageSize: number, opts: { have?: string[]; gone?: string[]; failOn?: { id: string; times: number } } = {}) {
    const all = Array.from({ length: n }, (_, i) => `t${i + 1}`);
    const have = new Set(opts.have ?? []);
    const gone = new Set(opts.gone ?? []);
    const fails = { ...(opts.failOn ?? { id: "", times: 0 }) };
    const calls = { pages: [] as (string | undefined)[], fetched: [] as string[] };
    const deps: BackfillDeps = {
        async listPage(token) {
            calls.pages.push(token);
            const start = token ? Number(token) : 0;
            const ids = all.slice(start, start + pageSize);
            const next = start + pageSize < all.length ? String(start + pageSize) : undefined;
            return { ids, next };
        },
        hasBodies: (id) => have.has(id),
        async fetchAndStore(id) {
            if (id === fails.id && fails.times > 0) {
                fails.times -= 1;
                throw new Error("429 rate limited");
            }
            if (gone.has(id)) return "gone";
            calls.fetched.push(id);
            have.add(id);
            return "stored";
        },
        now: () => "2026-10-20T12:00:00.000Z",
    };
    return { deps, calls, have };
}

/** Run ticks until done (or `max` ticks), persisting state between them like the sync loop does. */
async function runAll(deps: BackfillDeps, perTick: number, days = 90, max = 1000) {
    let state: ReturnType<typeof freshBackfill> | undefined;
    let ticks = 0;
    while (ticks < max) {
        ticks += 1;
        const r = await backfillStep(state, days, deps, perTick);
        state = r.state;
        if (state.done) break;
    }
    return { state: state!, ticks };
}

test("walks every page of the window and stores every thread exactly once, a few per tick", async () => {
    const m = mailbox(45, 10);
    const { state, ticks } = await runAll(m.deps, 8);
    assert.equal(state.done, true);
    assert.equal(m.calls.fetched.length, 45);
    assert.equal(new Set(m.calls.fetched).size, 45, "no thread fetched twice");
    assert.equal(m.calls.fetched[0], "t1", "newest first");
    assert.ok(ticks >= 6 && ticks <= 8, `45 threads at 8 a tick takes 6-7 ticks, took ${ticks}`);
    assert.equal(state.stored, 45);
});

test("a tick never stores more than the per-tick budget", async () => {
    const m = mailbox(30, 30);
    const r = await backfillStep(undefined, 90, m.deps, 7);
    assert.equal(r.stored, 7);
    assert.equal(m.calls.fetched.length, 7);
    assert.equal(r.state.done, false);
});

test("a page's leftover ids and the page token survive between ticks (resume after a restart)", async () => {
    const m = mailbox(25, 10);
    const first = await backfillStep(undefined, 90, m.deps, 4);
    // simulate a restart: only the JSON the sync_state held comes back
    const restored = JSON.parse(JSON.stringify(first.state));
    const second = await backfillStep(restored, 90, m.deps, 4);
    assert.deepEqual(m.calls.fetched, ["t1", "t2", "t3", "t4", "t5", "t6", "t7", "t8"]);
    assert.equal(second.stored, 4);
});

test("threads the store already holds are skipped and cost no fetch budget", async () => {
    const have = Array.from({ length: 25 }, (_, i) => `t${i + 1}`);
    const m = mailbox(30, 30, { have });
    const r = await backfillStep(undefined, 90, m.deps, 3);
    assert.deepEqual(m.calls.fetched, ["t26", "t27", "t28"], "the 25 held threads were skipped, then the budget was spent on new ones");
    assert.equal(r.state.skipped, 25);
});

test("a failure keeps the failing thread first in the queue and loses nothing", async () => {
    const m = mailbox(6, 6, { failOn: { id: "t3", times: 2 } });
    const a = await backfillStep(undefined, 90, m.deps, 10);
    assert.match(a.error!.message, /429/);
    assert.deepEqual(m.calls.fetched, ["t1", "t2"]);
    assert.equal(a.state.ids![0], "t3");
    const b = await backfillStep(a.state, 90, m.deps, 10);
    assert.ok(b.error, "still failing on the second try");
    const c = await backfillStep(b.state, 90, m.deps, 10);
    assert.equal(c.error, undefined);
    assert.equal(c.state.done, true);
    assert.deepEqual(m.calls.fetched, ["t1", "t2", "t3", "t4", "t5", "t6"]);
});

test("a listing failure is returned, not thrown, and the next tick asks for the same page again", async () => {
    let failOnce = true;
    const m = mailbox(5, 5);
    const flaky: BackfillDeps = {
        ...m.deps,
        async listPage(token) {
            if (failOnce) {
                failOnce = false;
                throw new Error("503");
            }
            return m.deps.listPage(token);
        },
    };
    const a = await backfillStep(undefined, 90, flaky, 10);
    assert.match(a.error!.message, /503/);
    assert.equal(a.stored, 0);
    const b = await backfillStep(a.state, 90, flaky, 10);
    assert.equal(b.state.done, true);
    assert.equal(m.calls.fetched.length, 5);
});

test("a thread deleted for good (404) is skipped and does not stop the walk", async () => {
    const m = mailbox(5, 5, { gone: ["t2"] });
    const { state } = await runAll(m.deps, 10);
    assert.equal(state.done, true);
    assert.deepEqual(m.calls.fetched, ["t1", "t3", "t4", "t5"]);
});

test("an empty mailbox finishes at once; a finished backfill does nothing again", async () => {
    const m = mailbox(0, 10);
    const r = await backfillStep(undefined, 90, m.deps, 10);
    assert.equal(r.state.done, true);
    const calls = m.calls.pages.length;
    const again = await backfillStep(r.state, 90, m.deps, 10);
    assert.equal(again.stored, 0);
    assert.equal(m.calls.pages.length, calls, "no listing once done");
});

test("a changed window starts the walk over, and a page full of held threads cannot loop for ever", async () => {
    const m = mailbox(20, 5);
    const r = await runAll(m.deps, 50, 90);
    assert.equal(r.state.done, true);
    const widened = await backfillStep(r.state, 180, m.deps, 50);
    assert.equal(widened.state.days, 180);
    assert.equal(widened.state.done, true, "everything was already held, so the wider walk ends without a fetch");
    assert.equal(m.calls.fetched.length, 20, "no thread was fetched a second time");
});

test("the time budget stops the walk and keeps the place; the next call carries on", async () => {
    const m = mailbox(50, 50);
    let allowed = 12; // the clock runs out after 12 loop turns
    const timed: BackfillDeps = { ...m.deps, shouldStop: () => allowed-- <= 0 };
    const a = await backfillStep(undefined, 90, timed, 1000);
    assert.ok(a.stored > 0 && a.stored < 50, `stopped part-way, stored ${a.stored}`);
    assert.equal(a.state.done, false);
    assert.equal(a.error, undefined, "running out of time is not an error");
    const b = await backfillStep(a.state, 90, m.deps, 1000);
    assert.equal(b.state.done, true);
    assert.equal(m.calls.fetched.length, 50);
    assert.equal(new Set(m.calls.fetched).size, 50);
});

test("a steady pace: one pause after each stored fetch (not after skipped threads, not after the last of the tick)", async () => {
    const m = mailbox(10, 10, { have: ["t1", "t2"] });
    let pauses = 0;
    const paced: BackfillDeps = { ...m.deps, pause: async () => void pauses++ };
    const r = await backfillStep(undefined, 90, paced, 4);
    assert.equal(r.stored, 4);
    assert.equal(pauses, 3, "4 stored = 3 gaps between them; the 2 held threads cost no pause");
});

test("settings: 90 days, up to 300 threads, 120 s and a 1 s pace by default; 0 days turns it off; junk falls back", () => {
    assert.deepEqual(backfillSettings({}), { days: 90, perTick: 300, budgetMs: 120_000, pauseMs: 1000 });
    assert.equal(backfillSettings({ SHINRAI_BACKFILL_PAUSE_MS: "0" }).pauseMs, 0);
    assert.equal(backfillSettings({ SHINRAI_BACKFILL_PAUSE_MS: "2500" }).pauseMs, 2500);
    assert.equal(backfillSettings({ SHINRAI_BACKFILL_DAYS: "0" }).days, 0);
    assert.equal(backfillSettings({ SHINRAI_BACKFILL_DAYS: "30", SHINRAI_BACKFILL_PER_TICK: "5" }).perTick, 5);
    assert.equal(backfillSettings({ SHINRAI_BACKFILL_PER_TICK: "abc" }).perTick, 300);
    assert.equal(backfillSettings({ SHINRAI_BACKFILL_BUDGET_S: "30" }).budgetMs, 30_000);
});

test("Gmail refusals: 429 and 403-with-a-rate-limit-reason are 'too fast'; a plain 403 (API off, scope missing) is not", () => {
    assert.equal(isRateLimited(429, ""), true);
    assert.equal(isRateLimited(403, '{"error":{"errors":[{"reason":"rateLimitExceeded"}]}}'), true);
    assert.equal(isRateLimited(403, '{"error":{"errors":[{"reason":"userRateLimitExceeded"}]}}'), true);
    assert.equal(isRateLimited(403, "Too many concurrent requests for user"), true);
    assert.equal(isRateLimited(403, '{"error":{"errors":[{"reason":"accessNotConfigured"}],"message":"Gmail API has not been used"}}'), false);
    assert.equal(isRateLimited(403, ""), false);
    assert.equal(isRateLimited(404, "rateLimitExceeded"), false);
    assert.match(gmailReason('{"error":{"errors":[{"reason":"rateLimitExceeded"}],"message":"Rate Limit Exceeded"}}'), /rateLimitExceeded.*Rate Limit/);
    assert.equal(gmailReason("not json at all"), "not json at all");
});

test("withRateLimitRetry waits and retries a rate-limited call, gives up after the last delay, and never retries other errors", async () => {
    const slept: number[] = [];
    const sleep = async (ms: number) => void slept.push(ms);
    const limited = () => Object.assign(new Error("403 rateLimitExceeded"), { rateLimited: true });

    let n = 0;
    const ok = await withRateLimitRetry(async () => { if (++n < 3) throw limited(); return "done"; }, { delaysMs: [10, 20, 30], sleep });
    assert.equal(ok, "done");
    assert.deepEqual(slept, [10, 20], "waited after each of the two refusals");

    slept.length = 0; n = 0;
    await assert.rejects(withRateLimitRetry(async () => { n++; throw limited(); }, { delaysMs: [1, 2], sleep }), /rateLimitExceeded/);
    assert.equal(n, 3, "the first try plus one per delay, then the error comes out");

    slept.length = 0; n = 0;
    await assert.rejects(withRateLimitRetry(async () => { n++; throw Object.assign(new Error("API off"), { status: 403 }); }, { sleep }), /API off/);
    assert.equal(n, 1, "a plain 403 is not retried");
    assert.deepEqual(slept, []);
});
