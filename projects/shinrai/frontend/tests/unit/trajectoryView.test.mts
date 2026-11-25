// Hermetic unit tests for the Assistant page's Trajectory: the live reducer's trajectory, the reload path, and the
// arithmetic the view draws from (src/lib/trajectoryView.ts).
//
// The rows are made by ../../../shared/trajectory.ts, the SAME file Core runs to store them (its own tests are in
// BE/tests/unit/trajectory.test.mts). What matters here is that the page feeds it correctly: every frame, at the
// time Core stamped on it, so the page's live rows are the rows Core stores.
//
// Run:
//   cd projects/shinrai/frontend
//   node --experimental-strip-types --test tests/unit/trajectoryView.test.mts

import { test } from "node:test";
import assert from "node:assert/strict";
import { register } from "node:module";

register("./_alias-hook.mjs", import.meta.url);

const { reduceTurnEvent } = await import("../../src/lib/turnReducer.ts");
const { formatDuration, hydrateTrajectory, laneSegments, runTotals, stepMatches } = await import("../../src/lib/trajectoryView.ts");
const { newTrajectory, trajectoryJson, trajectoryReduce } = await import("../../../shared/trajectory.ts");

const T0 = Date.parse("2026-11-16T10:00:00.000Z");
const at = (ms: number): string => new Date(T0 + ms).toISOString();

const FRAMES: Array<[number, Record<string, unknown>]> = [
    [0, { type: "run_started", run_id: "r1" }],
    [20, { type: "agent_sources", citations: [{ ref: 1, title: "Plan.pdf" }] }],
    [900, { type: "text_delta", delta: "Looking." }],
    [1200, { type: "tool_call_start", tool_id: "t1", name: "mail_search", why: '{"q":"invoice"}' }],
    [1700, { type: "tool_call_done", tool_id: "t1", name: "mail_search", ok: false, elapsed_ms: 500 }],
    [2400, { type: "text_delta", delta: "Nothing found." }],
    [2500, { type: "run_finished", run_id: "r1" }],
];

function emptyTurn(): any {
    return { id: "t1", role: "assistant", content: "", drafts: [], citations: [], verifications: {}, planSteps: [], streaming: true };
}

/** What the page builds from the frames as Core sends them (each stamped with its time). */
function liveTurn(frames = FRAMES): any {
    return frames.reduce((turn, [ms, ev]) => reduceTurnEvent(turn, { ...ev, ts: at(ms) }), emptyTurn());
}

/** What Core builds from the same frames, to store. */
function coreTrajectory(frames = FRAMES) {
    return frames.reduce((state, [ms, ev]) => trajectoryReduce(state, ev, T0 + ms), newTrajectory());
}

test("the page builds, live, exactly the rows Core stores for the same frames", () => {
    const turn = liveTurn();
    assert.deepEqual(turn.trajectory, coreTrajectory());
    assert.deepEqual(
        turn.trajectory.t.steps.map((s: any) => [s.kind, s.at, s.ms, s.label ?? s.text]),
        [
            ["context", 20, 0, "sources"],
            ["model", 20, 1180, "Looking."],
            ["tool", 1200, 500, "mail_search"],
            ["model", 1700, 800, "Nothing found."],
        ],
    );
    assert.equal(turn.trajectory.t.done, true);
    // The turn's other fields are still reduced as before.
    assert.equal(turn.content, "Looking.Nothing found.");
    assert.equal(turn.streaming, false);
    assert.equal(turn.tools[0].state, "failed");
});

test("a reloaded turn shows the stored rows, and they equal the live ones", () => {
    const stored = JSON.parse(trajectoryJson(coreTrajectory().t));
    const { trajectory } = hydrateTrajectory({ trajectory: stored });
    assert.ok(trajectory);
    assert.deepEqual(trajectory!.t, JSON.parse(JSON.stringify(liveTurn().trajectory.t)));
    // Anything that is not a trajectory gives no field: an older Core, an older turn, an edited row.
    for (const bad of [undefined, null, "", "x", 7, [], {}, { v: 1 }, { ...stored, steps: [{ kind: "shell", at: 0, ms: 0 }] }]) {
        assert.deepEqual(hydrateTrajectory({ trajectory: bad }), {}, JSON.stringify(bad));
    }
    assert.deepEqual(hydrateTrajectory({}), {});
});

test("a frame without a time does not start a trajectory, and one mid-run sits at the last known moment", () => {
    const none = reduceTurnEvent(emptyTurn(), { type: "text_delta", delta: "x" });
    assert.equal(none.trajectory, undefined);
    assert.equal(none.content, "x", "the turn itself is still reduced");
    const started = FRAMES.slice(0, 3).reduce((turn, [ms, ev]) => reduceTurnEvent(turn, { ...ev, ts: at(ms) }), emptyTurn());
    const unstamped = reduceTurnEvent(started, { type: "tool_call_start", tool_id: "t9", name: "files_list", ts: "not a date" });
    const row = unstamped.trajectory.t.steps.at(-1);
    assert.deepEqual([row.kind, row.at], ["tool", 900]);
});

test("reducing a frame never changes the turn it was given", () => {
    const turn = liveTurn(FRAMES.slice(0, 4));
    const before = JSON.stringify(turn);
    const next = reduceTurnEvent(turn, { ...FRAMES[4]![1], ts: at(1700) });
    assert.equal(JSON.stringify(turn), before);
    assert.notEqual(next.trajectory, turn.trajectory);
});

test("lanes: a model step is its wait then its writing, a tool call is one bar, a failure is marked", () => {
    const t = liveTurn().trajectory.t;
    assert.deepEqual(laneSegments(t), [
        { lane: "input", from: 20, to: 900, step: 1 },
        { lane: "model", from: 900, to: 1200, step: 1 },
        { lane: "tools", from: 1200, to: 1700, step: 2, failed: true },
        { lane: "input", from: 1700, to: 2400, step: 3 },
        { lane: "model", from: 2400, to: 2500, step: 3 },
    ]);
    assert.deepEqual(runTotals([t]), { modelSteps: 2, toolCalls: 1, waitMs: 1580, modelMs: 400, toolMs: 500 });
    assert.deepEqual(runTotals([t, t]).toolMs, 1000);
    assert.deepEqual(runTotals([]), { modelSteps: 0, toolCalls: 0, waitMs: 0, modelMs: 0, toolMs: 0 });
});

test("lanes: a row still running reaches the run's latest moment", () => {
    const midTool = liveTurn([...FRAMES.slice(0, 4), [1650, { type: "tool_progress", tool_id: "t1", name: "mail_search" }]]).trajectory.t;
    assert.deepEqual(laneSegments(midTool).at(-1), { lane: "tools", from: 1200, to: 1650, step: 2, open: true });
    // A model step that has written its first word and is still going: time passes on any later frame.
    const midModel = liveTurn([...FRAMES.slice(0, 3), [1000, { type: "thinking_summary", duration_ms: 5 }]]).trajectory.t;
    assert.deepEqual(laneSegments(midModel), [
        { lane: "input", from: 20, to: 900, step: 1 },
        { lane: "model", from: 900, to: 1000, step: 1, open: true },
    ]);
});

test("durations read the way people say them", () => {
    assert.deepEqual(
        [0, -5, Number.NaN, 40, 449, 940, 950, 1234, 9949, 9950, 59_400, 59_600, 65_000, 3_725_000].map(formatDuration),
        ["0 s", "0 s", "0 s", "0.1 s", "0.4 s", "0.9 s", "1 s", "1.2 s", "9.9 s", "10 s", "59 s", "1 m 00 s", "1 m 05 s", "62 m 05 s"],
    );
});

test("search matches a row's kind, name or text, in any case", () => {
    const tool = { kind: "tool" as const, label: "mail_search", text: '{"q":"Invoice"}' };
    assert.equal(stepMatches(tool, ""), true);
    assert.equal(stepMatches(tool, "   "), true);
    assert.equal(stepMatches(tool, "MAIL"), true);
    assert.equal(stepMatches(tool, "invoice"), true);
    assert.equal(stepMatches(tool, "tool"), true);
    assert.equal(stepMatches(tool, "calendar"), false);
    assert.equal(stepMatches({ kind: "model" as const }, "anything"), false);
});
