import assert from "node:assert/strict";
import { test } from "node:test";
import { createInFlightGuard, createLimiter, DeadlineExceeded, withDeadline } from "../../src/lib/google/syncLimits.ts";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

test("withDeadline lets quick work through and cuts off work that hangs", async () => {
    assert.equal(await withDeadline(sleep(5).then(() => "ok"), 500, "m"), "ok");
    const started = Date.now();
    await assert.rejects(withDeadline(new Promise(() => {}), 40, "mailbox a"), (e: unknown) => e instanceof DeadlineExceeded && /mailbox a/.test((e as Error).message));
    assert.ok(Date.now() - started < 400);
    await assert.rejects(withDeadline(Promise.reject(new Error("boom")), 500, "m"), /boom/);
});

test("the in-flight guard refuses a second start until the first has really ended", () => {
    const g = createInFlightGuard();
    assert.equal(g.begin("a"), true);
    assert.equal(g.begin("a"), false);
    assert.equal(g.begin("b"), true);
    g.end("a");
    assert.equal(g.begin("a"), true);
    assert.equal(g.size(), 2);
});

test("the limiter runs at most N at once and keeps every result", async () => {
    const run = createLimiter(2);
    let active = 0;
    let peak = 0;
    const job = (i: number) => run(async () => {
        active += 1;
        peak = Math.max(peak, active);
        await sleep(15);
        active -= 1;
        return i;
    });
    const out = await Promise.all([1, 2, 3, 4, 5, 6].map(job));
    assert.deepEqual(out, [1, 2, 3, 4, 5, 6]);
    assert.equal(peak, 2);
});

test("a failing job frees its place in the limiter", async () => {
    const run = createLimiter(1);
    await assert.rejects(run(async () => { throw new Error("x"); }), /x/);
    assert.equal(await run(async () => "next"), "next");
});
