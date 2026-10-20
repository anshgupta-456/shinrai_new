import assert from "node:assert/strict";
import test from "node:test";

import { calendarSyncPlan, calendarSyncedAt, forgetCalendarSyncs, noteCalendarSynced } from "../../src/lib/google/calendarFreshness.ts";
import { ensureCalendarSynced, forgetOnDemandCalendarSyncs } from "../../src/routes/calendar.ts";
import { GoogleNotConnectedError } from "../../src/lib/google/client.ts";

const COOL = 90_000;

test("never synced -> wait; synced recently -> none; older -> background", () => {
    assert.equal(calendarSyncPlan({ lastSyncedAt: 0, now: 1_000_000, cooldownMs: COOL }), "wait");
    assert.equal(calendarSyncPlan({ lastSyncedAt: 1_000_000 - 10_000, now: 1_000_000, cooldownMs: COOL }), "none");
    assert.equal(calendarSyncPlan({ lastSyncedAt: 1_000_000 - COOL - 1, now: 1_000_000, cooldownMs: COOL }), "background");
});

test("the poller's sync counts: it is recorded per mailbox", () => {
    forgetCalendarSyncs();
    assert.equal(calendarSyncedAt("t1", "corporate"), 0);
    noteCalendarSynced("t1", "corporate", 123);
    assert.equal(calendarSyncedAt("t1", "corporate"), 123);
    assert.equal(calendarSyncedAt("t1", "education"), 0);
    assert.equal(calendarSyncedAt("t2", "corporate"), 0);
});

function setup() {
    forgetCalendarSyncs();
    forgetOnDemandCalendarSyncs();
    const calls: number[] = [];
    let clock = 5_000_000;
    return {
        calls,
        advance: (ms: number) => (clock += ms),
        deps: (over: { delayMs?: number; fail?: Error } = {}) => ({
            hasAccount: () => true,
            now: () => clock,
            sync: async () => {
                calls.push(clock);
                if (over.delayMs) await new Promise((r) => setTimeout(r, over.delayMs));
                if (over.fail) throw over.fail;
            },
        }),
    };
}

test("the first request of a process waits for Google once; the ones after it (even with an EMPTY day) do not", async () => {
    const s = setup();
    assert.equal(await ensureCalendarSynced("t", "corporate", s.deps()), "waited");
    assert.equal(s.calls.length, 1);
    for (let i = 0; i < 5; i++) {
        s.advance(5_000);
        assert.equal(await ensureCalendarSynced("t", "corporate", s.deps()), "none", "an empty window is not a reason to ask Google again");
    }
    assert.equal(s.calls.length, 1);
});

test("a stale calendar answers at once and refreshes in the background (the request never waits for it)", async () => {
    const s = setup();
    await ensureCalendarSynced("t", "corporate", s.deps());
    s.advance(COOL + 1);
    const t0 = Date.now();
    const plan = await ensureCalendarSynced("t", "corporate", s.deps({ delayMs: 300 }));
    assert.equal(plan, "background");
    assert.ok(Date.now() - t0 < 120, "returned before the slow sync finished");
    assert.equal(s.calls.length, 2, "the refresh was started");
    await new Promise((r) => setTimeout(r, 350)); // let it finish so nothing leaks into the next test
});

test("a burst of requests while stale starts ONE refresh, not one each", async () => {
    const s = setup();
    await ensureCalendarSynced("t", "corporate", s.deps());
    s.advance(COOL + 1);
    const results = await Promise.all([1, 2, 3, 4].map(() => ensureCalendarSynced("t", "corporate", s.deps({ delayMs: 50 }))));
    assert.deepEqual(results.sort(), ["background", "none", "none", "none"]);
    assert.equal(s.calls.length, 2);
    await new Promise((r) => setTimeout(r, 80));
});

test("a poller sync counts as fresh: the route does not sync again right after it", async () => {
    const s = setup();
    noteCalendarSynced("t", "corporate", 5_000_000 - 20_000);
    assert.equal(await ensureCalendarSynced("t", "corporate", s.deps()), "none");
    assert.equal(s.calls.length, 0);
});

test("no Google account: nothing is asked; a failing sync never fails the request and is not retried in a tight loop", async () => {
    const s = setup();
    assert.equal(await ensureCalendarSynced("t", "corporate", { ...s.deps(), hasAccount: () => false }), "none");
    assert.equal(s.calls.length, 0);
    const failing = setup();
    assert.equal(await ensureCalendarSynced("t", "corporate", failing.deps({ fail: new Error("503 upstream") })), "waited", "the failure is swallowed (logged)");
    failing.advance(1_000);
    assert.equal(await ensureCalendarSynced("t", "corporate", failing.deps({ fail: new Error("503 upstream") })), "none", "and the cool-down applies after a failure too");
    assert.equal(failing.calls.length, 1);
    const gone = setup();
    assert.equal(await ensureCalendarSynced("t", "corporate", gone.deps({ fail: new GoogleNotConnectedError() })), "waited");
});
