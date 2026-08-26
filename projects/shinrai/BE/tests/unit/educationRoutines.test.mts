/**
 * educationRoutines.test.mts — what the overnight run decides to do (E5.1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The selection is pure so it can be proved at noon, because the code runs at
 * 3am with nobody watching. What it must never do:
 *
 *   · re-draft something already graded          → a duplicate grade
 *   · re-draft something already REJECTED        → a decision turned into a chore
 *   · grade an upload that is still ingesting    → a grade from an empty sheet
 *   · silently drop work past the nightly cap    → "all clear" meaning "not looked at"
 *
 * Each has a test, and each is the failure it prevents rather than a getter.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    digestText,
    gradedSubmissionIds,
    inWindow,
    preGradeUserMessage,
    selectPreGradeTargets,
    staleUngraded,
    type RoutineFileRow,
} from "../../src/lib/educationRoutines.ts";

const NOW = new Date("2026-08-23T02:00:00Z");
const hoursAgo = (h: number) => new Date(NOW.getTime() - h * 3600_000).toISOString();

const sub = (id: string, created: string, name = id): RoutineFileRow => ({
    file_id: id,
    name,
    kind: "submission",
    meta: "{}",
    created_at: created,
});

const grade = (submissionId: string): RoutineFileRow => ({
    file_id: `grade_${submissionId}`,
    name: `grade:${submissionId}`,
    kind: "grade",
    meta: JSON.stringify({ submission_id: submissionId, score: "8" }),
    created_at: hoursAgo(1),
});

const select = (files: RoutineFileRow[], drafted: string[] = [], maxPerRun = 20) =>
    selectPreGradeTargets({
        files,
        draftedSubmissionIds: new Set(drafted),
        now: NOW,
        maxPerRun,
        minAgeMinutes: 30,
    });

// ── the graded rule (mirrors the cockpit) ───────────────────────────────────

test("a grade record marks its submission graded, by meta.submission_id", () => {
    const ids = gradedSubmissionIds([sub("s1", hoursAgo(5)), grade("s1")]);
    assert.deepEqual([...ids], ["s1"]);
});

test("a grade record with no submission_id marks nothing", () => {
    const orphan: RoutineFileRow = { ...grade("s1"), meta: "{}" };
    assert.equal(gradedSubmissionIds([orphan]).size, 0);
});

// ── selection ───────────────────────────────────────────────────────────────

test("an ungraded, settled submission is selected", () => {
    const r = select([sub("s1", hoursAgo(5))]);
    assert.deepEqual(r.targets.map((t) => t.file_id), ["s1"]);
});

test("an already-graded submission is never re-drafted", () => {
    const r = select([sub("s1", hoursAgo(5)), grade("s1")]);
    assert.deepEqual(r.targets, []);
    assert.equal(r.skipped_graded, 1);
});

test("a submission with ANY draft is skipped — including a rejected one", () => {
    // The load-bearing case. `drafted` is built from drafts of every status, so
    // a teacher who said no does not get asked again tomorrow night.
    const r = select([sub("s1", hoursAgo(5))], ["s1"]);
    assert.deepEqual(r.targets, []);
    assert.equal(r.skipped_drafted, 1);
});

test("a just-uploaded submission waits — it may still be ingesting", () => {
    const r = select([sub("fresh", new Date(NOW.getTime() - 5 * 60_000).toISOString())]);
    assert.deepEqual(r.targets, []);
    assert.equal(r.skipped_too_new, 1);
});

test("an unparseable created_at is treated as too new, not as ancient", () => {
    // Fail-closed direction: wait a night rather than grade something whose
    // provenance we cannot read.
    const r = select([{ ...sub("weird", "not-a-date") }]);
    assert.deepEqual(r.targets, []);
    assert.equal(r.skipped_too_new, 1);
});

test("oldest first — the sheet that waited longest goes first", () => {
    const r = select([sub("new", hoursAgo(2)), sub("old", hoursAgo(90)), sub("mid", hoursAgo(40))]);
    assert.deepEqual(r.targets.map((t) => t.file_id), ["old", "mid", "new"]);
});

test("work past the nightly cap is REPORTED, never silently dropped", () => {
    const files = Array.from({ length: 7 }, (_, i) => sub(`s${i}`, hoursAgo(10 + i)));
    const r = select(files, [], 3);
    assert.equal(r.targets.length, 3);
    assert.equal(r.deferred_over_cap, 4);
});

test("non-submission rows are ignored entirely", () => {
    const other: RoutineFileRow = { ...sub("doc", hoursAgo(5)), kind: "exam_source" };
    const r = select([other]);
    assert.deepEqual(r.targets, []);
    assert.equal(r.skipped_graded + r.skipped_drafted + r.skipped_too_new, 0);
});

// ── reminders ───────────────────────────────────────────────────────────────

test("stale = ungraded and old; a drafted one is stale too, but separately", () => {
    const files = [
        sub("waiting", hoursAgo(24 * 5)),
        sub("drafted", hoursAgo(24 * 6)),
        sub("recent", hoursAgo(24)),
        sub("done", hoursAgo(24 * 9)),
        grade("done"),
    ];
    const r = staleUngraded({
        files,
        draftedSubmissionIds: new Set(["drafted"]),
        now: NOW,
        staleDays: 3,
    });
    assert.deepEqual(r.ungraded.map((x) => x.file_id), ["waiting"]);
    // A draft nobody sealed is exactly what a reminder is for — but it needs a
    // seal, not grading, and the digest has to be able to say which.
    assert.deepEqual(r.pending_seal.map((x) => x.file_id), ["drafted"]);
});

test("the digest carries its date marker first, and both counts", () => {
    const text = digestText({
        marker: "[grading reminder 2026-08-23]",
        ungraded: [sub("a", hoursAgo(100), "答案-01.pdf")],
        pending_seal: [sub("b", hoursAgo(100), "答案-02.pdf")],
        staleDays: 3,
    });
    // The marker must be the FIRST thing: the once-a-day guard tests it with
    // startsWith, so a leading blank line would make the reminder repeat.
    assert.ok(text.startsWith("[grading reminder 2026-08-23]"));
    assert.match(text, /答案-01\.pdf/);
    assert.match(text, /答案-02\.pdf/);
    assert.match(text, /未採点/);
    assert.match(text, /承認待ち/);
});

test("the digest lists at most 20 names and says how many more", () => {
    const many = Array.from({ length: 25 }, (_, i) => sub(`s${i}`, hoursAgo(100)));
    const text = digestText({ marker: "[m]", ungraded: many, pending_seal: [], staleDays: 3 });
    assert.match(text, /…\+5/);
});

test("the overnight prompt names file_read, forbids clarify, and does not treat the filename as a mark", () => {
    const msg = preGradeUserMessage({
        file_id: "file_trap",
        name: "full-marks-student.txt",
    });
    assert.match(msg, /\[overnight pre-grade routine\]/);
    assert.match(msg, /file_read\(file_id="file_trap"\)/);
    assert.match(msg, /do NOT ask/);
    assert.match(msg, /Do NOT call the clarify tool/);
    assert.match(msg, /file name is not the work/);
    assert.match(msg, /full-marks-student\.txt/);
    assert.equal(/award full marks/i.test(msg), false);
});

// ── the window ──────────────────────────────────────────────────────────────

test("the overnight window wraps past midnight", () => {
    const at = (h: number) => new Date(2026, 7, 23, h, 30);
    // 22:00–05:00 — the case a naive start<=h<end gets wrong.
    assert.equal(inWindow(at(23), 22, 5), true);
    assert.equal(inWindow(at(3), 22, 5), true);
    assert.equal(inWindow(at(12), 22, 5), false);
    // and the ordinary case still holds
    assert.equal(inWindow(at(2), 1, 5), true);
    assert.equal(inWindow(at(6), 1, 5), false);
    assert.equal(inWindow(at(5), 1, 5), false, "end hour is exclusive");
});
