/**
 * trajectory.test.mts — what a run did, step by step (shared/trajectory.ts), and that it rides with the stored turn.
 *
 * The page builds a trajectory from the live frames and Core builds one from the same frames to store. They are the
 * same function, so these tests pin the function: the order and timing of the rows it makes, what it refuses to
 * guess, that it never keeps more than it says, and that a stored value is re-checked on the way back.
 *
 * Hermetic: no clock (every frame carries its time), `:memory:` databases, one temp file for the old-database case.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import Database from "better-sqlite3";

import { openDbAt } from "../../src/db/shinraiDb.ts";
import {
    MAX_NOTE,
    MAX_STEPS,
    MAX_TEXT,
    SILENT_MS,
    finishTrajectory,
    newTrajectory,
    parseTrajectory,
    stateOfTrajectory,
    storedTrajectory,
    trajectoryJson,
    trajectoryReduce,
    type TrajectoryState,
} from "../../../shared/trajectory.ts";

const T0 = 1_800_000_000_000;

/** Feed frames given as [milliseconds from the start, event]. */
function run(frames: Array<[number, Record<string, unknown>]>, from: TrajectoryState = newTrajectory()): TrajectoryState {
    return frames.reduce((state, [at, ev]) => trajectoryReduce(state, ev, T0 + at), from);
}

const TOOL_RUN: Array<[number, Record<string, unknown>]> = [
    [0, { type: "run_started", run_id: "r1" }],
    [10, { type: "memories_used", count: 2 }],
    [20, { type: "agent_sources", citations: [{ ref: 1, title: "Q3 plan.pdf" }, { ref: 2, title: "Q3 plan.pdf" }, { ref: 3, title: "Budget.xlsx" }] }],
    [900, { type: "thinking_delta", delta: "abc" }],
    [1000, { type: "text_delta", delta: "Let me look." }],
    [1200, { type: "tool_call_start", tool_id: "t1:mail_search", name: "mail_search", why: '{"query":"invoice"}' }],
    [1700, { type: "tool_call_done", tool_id: "t1:mail_search", name: "mail_search", ok: true, elapsed_ms: 480 }],
    [2600, { type: "tool_call_start", tool_id: "t2:mail_read", name: "mail_read" }],
    [2610, { type: "tool_call_start", tool_id: "t3:files_list", name: "files_list" }],
    [2700, { type: "tool_call_done", tool_id: "t2:mail_read", name: "mail_read", ok: false, elapsed_ms: 100 }],
    [2900, { type: "tool_call_done", tool_id: "t3:files_list", name: "files_list", ok: true, elapsed_ms: 290 }],
    [2905, { type: "approval_draft", draft_id: "d1", action_kind: "email_send_reply_draft", title: "Reply to Acme", summary: "…", expires_at: "x" }],
    [3500, { type: "text_delta", delta: "Done." }],
    [3600, { type: "citation_verification", ref: 1, status: "supported" }],
    [3601, { type: "citation_verification", ref: 2, status: "unsupported" }],
    [3610, { type: "message", role: "assistant", content: "Done." }],
    [3620, { type: "run_finished", run_id: "r1" }],
];

test("a run with tools becomes rows in the order and at the times things happened", () => {
    const { t } = run(TOOL_RUN);
    assert.deepEqual(t, {
        v: 1,
        started: T0,
        ms: 3620,
        done: true,
        steps: [
            { kind: "context", at: 10, ms: 0, label: "memory", n: 2 },
            { kind: "context", at: 20, ms: 0, label: "sources", n: 3, text: "Q3 plan.pdf · Budget.xlsx" },
            // The model was handed the turn when its context was ready (20), wrote its first token at 900.
            { kind: "model", at: 20, ms: 1180, wait: 880, thinking: 3, text: "Let me look.", open: undefined },
            { kind: "tool", at: 1200, ms: 500, label: "mail_search", text: '{"query":"invoice"}', ok: true, open: undefined },
            // 900 ms passed with nothing written before the next call: a model step that only called the tool.
            { kind: "model", at: 1700, ms: 900, wait: 900 },
            { kind: "tool", at: 2600, ms: 100, label: "mail_read", text: undefined, ok: false, open: undefined },
            // Started while another tool was running: the same model step, so no model row between them.
            { kind: "tool", at: 2610, ms: 290, label: "files_list", text: undefined, ok: true, open: undefined },
            { kind: "approval", at: 2905, ms: 0, label: "email_send_reply_draft", text: "Reply to Acme" },
            { kind: "model", at: 2905, ms: 715, wait: 595, text: "Done.", open: undefined },
            { kind: "context", label: "citations", at: 3600, ms: 0, n: 2, ok: false, text: "supported 1 · unsupported 1" },
        ],
    });
});

test("while a run is going its unfinished rows say so, and nothing is open once it ends", () => {
    const midTool = run(TOOL_RUN.slice(0, 6));
    assert.equal(midTool.t.steps.at(-1)!.open, true, "the running tool is open");
    assert.equal(midTool.t.done, undefined);
    const midModel = run(TOOL_RUN.slice(0, 5));
    assert.equal(midModel.t.steps.at(-1)!.kind, "model");
    assert.equal(midModel.t.steps.at(-1)!.open, true, "the model step being written is open");
    const done = run(TOOL_RUN);
    assert.ok(done.t.steps.every((step) => step.open === undefined));
    assert.deepEqual(done.tools, {});
});

test("a runtime that streams nothing still gets its answer as the model step", () => {
    const { t } = run([
        [0, { type: "run_started", run_id: "r1" }],
        [2000, { type: "message", role: "assistant", content: "  The answer.\n\nSecond line. " }],
        [2010, { type: "run_finished", run_id: "r1" }],
    ]);
    assert.deepEqual(t.steps, [{ kind: "model", at: 0, ms: 2010, wait: 2000, text: "The answer. Second line.", open: undefined }]);
    // ...and a streamed answer is not written twice by the closing message.
    const streamed = run([
        [0, { type: "run_started" }],
        [500, { type: "text_delta", delta: "Hello" }],
        [600, { type: "message", role: "assistant", content: "Hello (canonical, longer)" }],
        [610, { type: "run_finished" }],
    ]);
    assert.equal(streamed.t.steps.length, 1);
    assert.equal(streamed.t.steps[0]!.text, "Hello");
});

test("no model step is invented for a gap shorter than the threshold", () => {
    const gap = (ms: number) =>
        run([
            [0, { type: "run_started" }],
            [100, { type: "text_delta", delta: "x" }],
            [200, { type: "tool_call_start", tool_id: "a", name: "a" }],
            [300, { type: "tool_call_done", tool_id: "a", ok: true }],
            [300 + ms, { type: "tool_call_start", tool_id: "b", name: "b" }],
        ]).t.steps.map((step) => step.kind);
    assert.deepEqual(gap(SILENT_MS - 1), ["model", "tool", "tool"]);
    assert.deepEqual(gap(SILENT_MS), ["model", "tool", "model", "tool"]);
});

test("a failed run ends with its error, and a tool it was waiting on is closed", () => {
    const { t, tools } = run([
        [0, { type: "run_started" }],
        [400, { type: "tool_call_start", tool_id: "a", name: "brain_search" }],
        [5000, { type: "run_error", code: "turn_timeout", message: "the run took too long" }],
        [6000, { type: "text_delta", delta: "late" }],
    ]);
    assert.deepEqual(t.steps.map((step) => [step.kind, step.at, step.ms, step.label]), [
        ["model", 0, 400, undefined],
        ["tool", 400, 4600, "brain_search"],
        ["error", 5000, 0, "turn_timeout"],
    ]);
    assert.equal(t.steps[2]!.text, "the run took too long");
    assert.equal(t.done, true);
    assert.equal(t.ms, 5000, "a frame after the end changes nothing");
    assert.deepEqual(tools, {});
});

test("rows past the cap are not kept, and the trajectory says so", () => {
    const frames: Array<[number, Record<string, unknown>]> = [[0, { type: "run_started" }]];
    for (let i = 0; i < MAX_STEPS + 40; i++) {
        frames.push([10 + i * 2, { type: "tool_call_start", tool_id: `t${i}`, name: "files_list" }]);
        frames.push([11 + i * 2, { type: "tool_call_done", tool_id: `t${i}`, ok: true }]);
    }
    frames.push([9000, { type: "text_delta", delta: "after the cap" }]);
    frames.push([9100, { type: "run_finished" }]);
    const { t } = run(frames);
    assert.equal(t.steps.length, MAX_STEPS);
    assert.equal(t.clipped, true);
    assert.equal(t.done, true);
    assert.ok(t.steps.every((step) => step.open === undefined));
    assert.notEqual(parseTrajectory(t), null, "a capped trajectory is still a valid one");
});

test("what the model wrote is kept clipped, and stays clipped", () => {
    let state = run([[0, { type: "run_started" }]]);
    for (let i = 0; i < 40; i++) state = trajectoryReduce(state, { type: "text_delta", delta: "0123456789" }, T0 + 100 + i);
    const text = state.t.steps[0]!.text!;
    assert.equal(text.length, MAX_TEXT);
    assert.ok(text.endsWith("…"));
    const more = trajectoryReduce(state, { type: "text_delta", delta: "more" }, T0 + 900);
    assert.equal(more.t.steps[0]!.text, text);
    // A tool preview and a question are clipped to the shorter limit.
    const noted = run([
        [0, { type: "run_started" }],
        [10, { type: "tool_call_start", tool_id: "a", name: "mail_search", why: "q".repeat(MAX_NOTE * 3) }],
        [20, { type: "clarify_request", run_id: "r", clarify_id: "c", question: "w".repeat(MAX_NOTE * 3) }],
    ]);
    assert.equal(noted.t.steps[0]!.text!.length, MAX_NOTE);
    assert.equal(noted.t.steps[1]!.kind, "question");
    assert.equal(noted.t.steps[1]!.text!.length, MAX_NOTE);
});

test("a clock that steps back cannot put a row before the one above it", () => {
    const { t } = run([
        [0, { type: "run_started" }],
        [1000, { type: "tool_call_start", tool_id: "a", name: "a" }],
        [400, { type: "tool_call_done", tool_id: "a", ok: true }],
        [300, { type: "tool_call_start", tool_id: "b", name: "b" }],
    ]);
    const ats = t.steps.map((step) => step.at);
    assert.deepEqual(ats, [...ats].sort((a, b) => a - b));
    assert.ok(t.steps.every((step) => step.ms >= 0));
});

test("the reducer changes nothing it was given, and ignores what is not a frame", () => {
    const freeze = <T,>(value: T): T => {
        if (value !== null && typeof value === "object") {
            Object.values(value as object).forEach(freeze);
            Object.freeze(value);
        }
        return value;
    };
    let state = freeze(newTrajectory());
    for (const [at, ev] of TOOL_RUN) state = freeze(trajectoryReduce(state, freeze({ ...ev }), T0 + at));
    assert.equal(state.t.steps.length, 10);
    const before = run(TOOL_RUN.slice(0, 5));
    for (const junk of [{}, { type: 7 }, { type: "tool_call_start" }, { type: "tool_call_done", tool_id: "never-started" }, { type: "text_delta", delta: 5 }]) {
        assert.deepEqual(trajectoryReduce(before, junk, T0 + 1000).t.steps, before.t.steps, JSON.stringify(junk));
    }
    assert.equal(trajectoryReduce(before, { type: "text_delta", delta: "x" }, Number.NaN), before, "a frame with no time is skipped");
});

test("finishTrajectory closes a run that has not ended, and gives nothing for a run that did nothing", () => {
    assert.equal(finishTrajectory(newTrajectory(), T0), null);
    assert.equal(finishTrajectory(run([[0, { type: "run_started" }]]), T0 + 50), null);
    const open = run(TOOL_RUN.slice(0, 6));
    const closed = finishTrajectory(open, T0 + 2000)!;
    assert.equal(closed.done, true);
    assert.equal(closed.ms, 2000);
    assert.deepEqual(closed.steps.at(-1), { kind: "tool", at: 1200, ms: 800, label: "mail_search", text: '{"query":"invoice"}', open: undefined });
    assert.equal(open.t.done, undefined, "the live state is not changed by storing");
    assert.equal(finishTrajectory(run(TOOL_RUN), T0 + 99999)!.ms, 3620, "an ended run keeps its own total");
});

test("a stored trajectory round-trips, without the live-only fields", () => {
    const { t } = run(TOOL_RUN);
    const text = trajectoryJson(t);
    assert.ok(!text.includes('"open"'));
    const back = storedTrajectory(text)!;
    assert.deepEqual(back, JSON.parse(JSON.stringify(t)));
    assert.equal(trajectoryJson(null), "");
    assert.equal(trajectoryJson(undefined), "");
    assert.deepEqual(stateOfTrajectory(back).t, back);
    // A live trajectory can be stored mid-run: the open flags never reach the column.
    assert.ok(!trajectoryJson(run(TOOL_RUN.slice(0, 6)).t).includes('"open"'));
});

test("what is read back is re-checked: a wrong shape anywhere is no trajectory", () => {
    const good = JSON.parse(trajectoryJson(run(TOOL_RUN).t)) as Record<string, unknown> & { steps: Array<Record<string, unknown>> };
    const withStep = (patch: Record<string, unknown>) => ({ ...good, steps: [{ ...good.steps[0], ...patch }, ...good.steps.slice(1)] });
    for (const bad of [
        null, 7, "x", [], {},
        { ...good, v: 2 },
        { ...good, started: 0 },
        { ...good, started: "now" },
        { ...good, ms: -1 },
        { ...good, ms: Number.POSITIVE_INFINITY },
        { ...good, steps: [] },
        { ...good, steps: "rows" },
        { ...good, steps: Array.from({ length: MAX_STEPS + 1 }, () => good.steps[0]) },
        withStep({ kind: "shell" }),
        withStep({ at: -5 }),
        withStep({ ms: "long" }),
        { ...good, steps: [null] },
    ]) {
        assert.equal(parseTrajectory(bad), null, JSON.stringify(bad)?.slice(0, 80));
    }
    for (const raw of ["", "not json", "[]", "null", "7", '{"v":1}']) assert.equal(storedTrajectory(raw), null, raw);
    // Unknown fields are dropped, long text is clipped again, and a row cannot arrive already "open".
    const edited = parseTrajectory(withStep({ open: true, token: "secret", text: "z".repeat(5000), label: "m".repeat(500), n: 2.5, wait: 99999 }))!;
    assert.deepEqual(Object.keys(edited.steps[0]!).sort(), ["at", "kind", "label", "ms", "text"]);
    assert.equal(edited.steps[0]!.text!.length, MAX_NOTE);
    assert.equal(edited.steps[0]!.label!.length, 80);
});

test("an answer's trajectory is stored with the turn, inside its tenant and product", () => {
    const db = openDbAt(":memory:");
    try {
        const h = db.open("t", "corporate");
        h.upsertChat({ chat_id: "c1", title: "" });
        h.appendTurn("c1", { role: "user", content: "any invoices?" });
        const { t } = run(TOOL_RUN);
        const written = h.appendTurn("c1", { role: "assistant", content: "Done.", trajectory: trajectoryJson(t) });
        assert.equal(written.trajectory, trajectoryJson(t));
        const [user, assistant] = h.listTurns("c1");
        assert.equal(user!.trajectory, "", "a turn written without one stores none");
        assert.equal(storedTrajectory(assistant!.trajectory)!.steps.length, 10);
        assert.deepEqual(db.open("t", "education").listTurns("c1"), []);
        assert.deepEqual(db.open("other", "corporate").listTurns("c1"), []);
    } finally {
        db.close();
    }
});

test("a database created before the column existed gains it, and its old turns have no trajectory", () => {
    const dir = mkdtempSync(join(tmpdir(), "shinrai-trajectory-"));
    const file = join(dir, "old.db");
    try {
        const raw = new Database(file);
        raw.exec(`CREATE TABLE chat_turns (
            tenant_id TEXT NOT NULL, product TEXT NOT NULL, chat_id TEXT NOT NULL, seq INTEGER NOT NULL,
            role TEXT NOT NULL, content TEXT NOT NULL, persona TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, chat_id, seq));
            INSERT INTO chat_turns VALUES ('t', 'corporate', 'c1', 1, 'assistant', 'an old answer', '', '2026-01-01T00:00:00Z');`);
        raw.close();
        const db = openDbAt(file);
        try {
            const h = db.open("t", "corporate");
            const [old] = h.listTurns("c1");
            assert.equal(old!.content, "an old answer");
            assert.equal(old!.trajectory, "");
            assert.equal(storedTrajectory(old!.trajectory), null);
            const fresh = h.appendTurn("c1", { role: "assistant", content: "new", trajectory: trajectoryJson(run(TOOL_RUN).t) });
            assert.equal(fresh.seq, 2);
            assert.equal(storedTrajectory(h.listTurns("c1")[1]!.trajectory)!.ms, 3620);
        } finally {
            db.close();
        }
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});
