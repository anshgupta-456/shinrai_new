/**
 * sync_catchup.test.mts — how many changed threads one sync tick fetches, and in which order.
 * After a gap (an expired login) 229 changed threads were fetched 10 per 3-minute tick, oldest change first, so the newest
 * mail on screen stayed two days old for over an hour. Now: up to 100 per tick, the most recent conversations first.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

process.env.SHINRAI_DB_PATH = join(mkdtempSync(join(tmpdir(), "shinrai-catchup-")), "c.db");
const { deltaSyncSettings, newestFirst } = await import("../../src/lib/google/sync.ts");

test("100 threads per tick by default, about one a second, ending before the next 3-minute tick", () => {
    assert.deepEqual(deltaSyncSettings({}), { perTick: 100, pauseMs: 600, budgetMs: 160_000 });
    assert.deepEqual(deltaSyncSettings({ SHINRAI_SYNC_THREADS_PER_TICK: "40", SHINRAI_SYNC_PAUSE_MS: "0", SHINRAI_SYNC_BUDGET_S: "60" }), {
        perTick: 40,
        pauseMs: 0,
        budgetMs: 60_000,
    });
    // nonsense falls back to the defaults; a huge number is capped
    assert.equal(deltaSyncSettings({ SHINRAI_SYNC_THREADS_PER_TICK: "abc" }).perTick, 100);
    assert.equal(deltaSyncSettings({ SHINRAI_SYNC_THREADS_PER_TICK: "-5" }).perTick, 100);
    assert.equal(deltaSyncSettings({ SHINRAI_SYNC_THREADS_PER_TICK: "100000" }).perTick, 500);
    assert.equal(deltaSyncSettings({ SHINRAI_SYNC_PAUSE_MS: "-1" }).pauseMs, 600);
});

test("the backlog is ordered by Gmail's newest-first listing; threads it did not list keep their order after", () => {
    const historyOrder = ["old1", "old2", "mid", "new", "notListedA", "newest", "notListedB"];
    const gmailNewestFirst = ["newest", "new", "mid", "elsewhere", "old2", "old1"];
    assert.deepEqual(newestFirst(historyOrder, gmailNewestFirst), ["newest", "new", "mid", "old2", "old1", "notListedA", "notListedB"]);
    assert.deepEqual(newestFirst(historyOrder, []), historyOrder, "no listing: unchanged");
    assert.deepEqual(newestFirst([], gmailNewestFirst), []);
    // nothing is lost or duplicated
    const out = newestFirst(historyOrder, gmailNewestFirst);
    assert.deepEqual([...out].sort(), [...historyOrder].sort());
});
