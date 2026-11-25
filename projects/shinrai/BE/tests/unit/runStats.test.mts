/**
 * runStats.test.mts — a runtime's usage/context report, made safe for the wire.
 *
 * The emitter rejects a malformed frame, and `run_finished` is the frame that closes a good answer: whatever
 * runStatsOf returns must ALWAYS pass assertShinraiEvent, and a runtime that reports nothing must change nothing.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { runStatsOf } from "../../src/lib/runStats.ts";
import { assertShinraiEvent, MalformedShinraiEvent } from "../../../events/protocol.ts";

test("a complete report is passed on as whole numbers", () => {
    const stats = runStatsOf({
        usage: { input_tokens: 6312.4, output_tokens: 212, total_tokens: 6524 },
        context: { used_tokens: 6524, window_tokens: 32768, steps: 2, history_dropped: 3, results_pruned: 1 },
    });
    assert.deepEqual(stats, {
        usage: { input_tokens: 6312, output_tokens: 212 },
        context: { used_tokens: 6524, window_tokens: 32768, steps: 2, history_dropped: 3, results_pruned: 1 },
    });
    assert.doesNotThrow(() => assertShinraiEvent({ type: "run_finished", run_id: "r1", ...stats }));
});

test("a runtime that reports nothing changes nothing", () => {
    assert.deepEqual(runStatsOf({}), {});
    assert.deepEqual(runStatsOf({ usage: undefined, context: null }), {});
});

test("half a report is dropped, never guessed", () => {
    assert.deepEqual(runStatsOf({ usage: { input_tokens: 10 } }), {});
    assert.deepEqual(runStatsOf({ context: { used_tokens: 10 } }), {});
    // A meter with no window is not a reading.
    assert.deepEqual(runStatsOf({ context: { used_tokens: 10, window_tokens: 0 } }), {});
    // The optional counts fall away one by one; the reading stays.
    assert.deepEqual(runStatsOf({ context: { used_tokens: 10, window_tokens: 100, steps: "2", history_dropped: -1 } }), {
        context: { used_tokens: 10, window_tokens: 100 },
    });
});

test("nothing malformed can reach the frame — whatever comes in, the frame still validates", () => {
    const hostile: unknown[] = [
        "x", 7, [], [1, 2], null, true,
        { input_tokens: "12", output_tokens: 3 },
        { input_tokens: Number.NaN, output_tokens: 3 },
        { input_tokens: Number.POSITIVE_INFINITY, output_tokens: 3 },
        { input_tokens: -5, output_tokens: 3 },
        { input_tokens: 1e12, output_tokens: 3 },
        { used_tokens: {}, window_tokens: 32768 },
        { used_tokens: 5, window_tokens: "32768" },
        { used_tokens: 5, window_tokens: -1 },
    ];
    for (const usage of hostile) {
        for (const context of hostile) {
            const stats = runStatsOf({ usage, context });
            assert.deepEqual(stats, {}, `${JSON.stringify(usage)} / ${JSON.stringify(context)}`);
            assert.doesNotThrow(() => assertShinraiEvent({ type: "run_finished", run_id: "r1", ...stats }));
        }
    }
});

test("the protocol itself refuses a malformed report, so the sanitiser is load-bearing", () => {
    const bad = [
        { usage: "x" },
        { usage: { input_tokens: "1", output_tokens: 2 } },
        { usage: { input_tokens: 1 } },
        { context: [] },
        { context: { used_tokens: 1 } },
        { context: { used_tokens: 1, window_tokens: Number.NaN } },
    ];
    for (const extra of bad) {
        assert.throws(() => assertShinraiEvent({ type: "run_finished", run_id: "r1", ...extra }), MalformedShinraiEvent, JSON.stringify(extra));
    }
    // And a plain run_finished is as valid as it always was.
    assert.doesNotThrow(() => assertShinraiEvent({ type: "run_finished", run_id: "r1" }));
});
