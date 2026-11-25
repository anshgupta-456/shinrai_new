// Hermetic unit tests for src/lib/runStats.ts — the numbers behind the answer's token line and the composer's
// context meter.
//
// The module is pure and imports nothing, so --experimental-strip-types loads it with no React, Next or CSS.
// One filesystem read is deliberate: it pins the field names this module reads to the ones the Core protocol
// declares for `run_finished`. A renamed field on either side would leave the meter silently empty.
//
// Run:
//   cd projects/shinrai/frontend
//   node --experimental-strip-types --test tests/unit/runStats.test.mts

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { parseRunStats, hydrateRunStats, contextOccupancy, formatTokens, latestContext, latestUsage, contextLevel } = await import("../../src/lib/runStats.ts");

test("reads usage and context from a run_finished frame", () => {
    const stats = parseRunStats({
        type: "run_finished",
        run_id: "r1",
        usage: { input_tokens: 6312, output_tokens: 212 },
        context: { used_tokens: 6524, window_tokens: 32768, steps: 2, history_dropped: 3, results_pruned: 1 },
    });
    assert.deepEqual(stats, {
        usage: { inputTokens: 6312, outputTokens: 212 },
        context: { usedTokens: 6524, windowTokens: 32768, steps: 2, historyDropped: 3, resultsPruned: 1 },
    });
});

test("a frame without stats gives nothing to show", () => {
    assert.equal(parseRunStats({ type: "run_finished", run_id: "r1" }), undefined);
    assert.equal(parseRunStats({ type: "run_finished", run_id: "r1", usage: {}, context: {} }), undefined);
});

test("never shows half a reading or a divide-by-zero", () => {
    assert.equal(parseRunStats({ usage: { input_tokens: 5 } }), undefined);
    assert.equal(parseRunStats({ context: { used_tokens: 5, window_tokens: 0 } }), undefined);
    assert.equal(parseRunStats({ context: { used_tokens: "5", window_tokens: 100 } }), undefined);
    assert.equal(parseRunStats({ usage: { input_tokens: Number.NaN, output_tokens: 1 } }), undefined);
    assert.deepEqual(parseRunStats({ usage: "x", context: { used_tokens: 5, window_tokens: 100, steps: -2 } }), {
        context: { usedTokens: 5, windowTokens: 100 },
    });
});

test("occupancy is a whole percent, capped at 100", () => {
    assert.deepEqual(contextOccupancy({ usedTokens: 6524, windowTokens: 32768 }), { percent: 20, usedTokens: 6524, windowTokens: 32768 });
    assert.equal(contextOccupancy({ usedTokens: 0, windowTokens: 32768 })?.percent, 0);
    assert.equal(contextOccupancy({ usedTokens: 40000, windowTokens: 32768 })?.percent, 100);
    assert.equal(contextOccupancy(null), null);
    assert.equal(contextOccupancy(undefined), null);
    assert.equal(contextOccupancy({ usedTokens: 5, windowTokens: 0 }), null);
});

test("token counts read the way people say them", () => {
    assert.equal(formatTokens(0), "0");
    assert.equal(formatTokens(812), "812");
    assert.equal(formatTokens(6312), "6.3K");
    assert.equal(formatTokens(32768), "32.8K");
    assert.equal(formatTokens(131072), "131K");
    assert.equal(formatTokens(2_400_000), "2.4M");
    assert.equal(formatTokens(Number.NaN), "0");
    assert.equal(formatTokens(-4), "0");
});

test("the meter follows the newest answer that carries a reading", () => {
    const older = { runStats: { context: { usedTokens: 1000, windowTokens: 32768 } } };
    const newer = { runStats: { context: { usedTokens: 9000, windowTokens: 32768 } } };
    assert.equal(latestContext([]), null);
    assert.equal(latestContext([{}, {}]), null);
    assert.deepEqual(latestContext([older, {}, newer, {}]), newer.runStats.context);
    // A user turn or a failed answer after it does not blank the meter.
    assert.deepEqual(latestContext([older, {}, { runStats: { usage: { inputTokens: 1, outputTokens: 1 } } }]), older.runStats.context);
    // The panel's "last answer" line follows the newest answer that reported usage.
    assert.equal(latestUsage([older, {}]), null);
    assert.deepEqual(
        latestUsage([{ runStats: { usage: { inputTokens: 9, outputTokens: 2 } } }, {}, { runStats: { usage: { inputTokens: 40, outputTokens: 7 } } }, {}]),
        { inputTokens: 40, outputTokens: 7 },
    );
});

test("a reloaded chat gets its stats back from the stored turn", () => {
    // What Core returns on GET /agent/chats/:id/turns: the stored report as an object, or null.
    const stored = { usage: { input_tokens: 23200, output_tokens: 71 }, context: { used_tokens: 11900, window_tokens: 32768, steps: 2 } };
    assert.deepEqual(hydrateRunStats({ run_stats: stored }), {
        runStats: { usage: { inputTokens: 23200, outputTokens: 71 }, context: { usedTokens: 11900, windowTokens: 32768, steps: 2 } },
    });
    // No stats, an old Core that sends none, or anything malformed: the turn simply has no runStats key.
    for (const row of [{}, { run_stats: null }, { run_stats: "" }, { run_stats: "{}" }, { run_stats: [] }, { run_stats: { usage: { input_tokens: "x" } } }]) {
        assert.deepEqual(hydrateRunStats(row), {}, JSON.stringify(row));
    }
    // And the meter then follows it exactly as it follows a live answer.
    const turns = [{}, hydrateRunStats({ run_stats: stored })];
    assert.deepEqual(latestContext(turns), { usedTokens: 11900, windowTokens: 32768, steps: 2 });
    assert.deepEqual(latestUsage(turns), { inputTokens: 23200, outputTokens: 71 });
});

test("the ring warns before the window is full", () => {
    assert.equal(contextLevel(0), "ok");
    assert.equal(contextLevel(69), "ok");
    assert.equal(contextLevel(70), "high");
    assert.equal(contextLevel(89), "high");
    assert.equal(contextLevel(90), "full");
    assert.equal(contextLevel(100), "full");
});

test("field names match the Core protocol's run_finished", () => {
    const protocol = readFileSync(new URL("../../../events/protocol.ts", import.meta.url), "utf8");
    const usage = protocol.slice(protocol.indexOf("export interface RunUsage"), protocol.indexOf("export interface RunContext"));
    const context = protocol.slice(protocol.indexOf("export interface RunContext"), protocol.indexOf("export interface RunFinishedEvent"));
    for (const field of ["input_tokens", "output_tokens"]) assert.ok(usage.includes(`${field}:`), `protocol RunUsage should declare ${field}`);
    for (const field of ["used_tokens", "window_tokens"]) assert.ok(context.includes(`${field}:`), `protocol RunContext should declare ${field}`);
    for (const field of ["steps", "history_dropped", "results_pruned"]) assert.ok(context.includes(`${field}?:`), `protocol RunContext should declare ${field}`);
    const mine = readFileSync(new URL("../../src/lib/runStats.ts", import.meta.url), "utf8");
    for (const field of ["input_tokens", "output_tokens", "used_tokens", "window_tokens", "steps", "history_dropped", "results_pruned"]) {
        assert.ok(mine.includes(`.${field}`), `runStats.ts should read ${field}`);
    }
});
