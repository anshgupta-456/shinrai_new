/**
 * gradebook.test.mts — the class view tells a teacher the truth.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Two properties carry the weight, and both are ways a gradebook can lie
 * quietly rather than crash:
 *
 *   a blank is not a zero — averaging an ungraded question as 0 deflates the
 *   class and makes the grader look harsher than it was;
 *
 *   a duplicate is reported, not merged — two grades for one submission is the
 *   situation the teacher must adjudicate (E2.5), so silently averaging or
 *   last-writing them destroys the only signal that there is a problem.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    buildGradebook,
    gradebookCsv,
    gradebookRecordSource,
    type GradeRecordRow,
} from "../../src/lib/gradebook.ts";

function rec(
    file_id: string,
    submission_id: string,
    items: { q: string; a: number; m: number }[],
    created_at = "2026-08-23T10:00:00Z",
    score?: number,
): GradeRecordRow {
    return {
        file_id,
        name: `grade:${submission_id}`,
        kind: "grade",
        created_at,
        meta: JSON.stringify({
            submission_id,
            ...(score !== undefined ? { score: String(score) } : {}),
            per_question_json: JSON.stringify(
                items.map((i) => ({ question_id: i.q, awarded: i.a, max: i.m })),
            ),
        }),
    };
}

test("a class of three becomes a matrix with per-question stats", () => {
    const gb = buildGradebook([
        rec("g1", "sub-a", [{ q: "q1", a: 5, m: 5 }, { q: "q2", a: 0, m: 5 }]),
        rec("g2", "sub-b", [{ q: "q1", a: 3, m: 5 }, { q: "q2", a: 5, m: 5 }]),
        rec("g3", "sub-c", [{ q: "q1", a: 4, m: 5 }, { q: "q2", a: 5, m: 5 }]),
    ]);
    assert.deepEqual(gb.students.map((s) => s.submission_id), ["sub-a", "sub-b", "sub-c"]);
    assert.deepEqual(gb.questions.map((q) => q.question_id), ["q1", "q2"]);
    assert.equal(gb.questions[0].mean, 4);
    assert.equal(gb.questions[0].full_marks, 1);
    assert.equal(gb.questions[1].zero_marks, 1);
    assert.equal(gb.class_max, 10);
    // Rounded to 3dp on purpose: a gradebook showing 7.333333333333333 is unreadable.
    assert.equal(gb.class_mean, 7.333);
});

test("A BLANK IS NOT A ZERO — an ungraded question is excluded from its mean", () => {
    const gb = buildGradebook([
        rec("g1", "sub-a", [{ q: "q1", a: 4, m: 5 }, { q: "q2", a: 2, m: 5 }]),
        // sub-b was never graded on q2 (illegible, skipped, whatever).
        rec("g2", "sub-b", [{ q: "q1", a: 2, m: 5 }]),
    ]);
    const q2 = gb.questions.find((q) => q.question_id === "q2")!;
    assert.equal(q2.graded, 1, "only the student actually graded on q2 counts");
    assert.equal(q2.mean, 2, "mean over 1 student, NOT (2+0)/2 = 1");
    assert.equal(q2.zero_marks, 0, "an absent mark is not a zero mark");
    // …and the student's own total is not inflated by a phantom column either.
    assert.equal(gb.students.find((s) => s.submission_id === "sub-b")!.max, 5);
});

test("A DUPLICATE IS REPORTED, NOT MERGED — newest wins, collision surfaced", () => {
    const gb = buildGradebook([
        rec("g-old", "sub-a", [{ q: "q1", a: 1, m: 5 }], "2026-08-23T09:00:00Z"),
        rec("g-new", "sub-a", [{ q: "q1", a: 5, m: 5 }], "2026-08-23T11:00:00Z"),
    ]);
    assert.equal(gb.students.length, 1, "one student, not two rows");
    assert.equal(gb.students[0].record_id, "g-new", "the newest record is used");
    assert.equal(gb.students[0].awarded, 5);
    assert.deepEqual(gb.duplicates, [{ submission_id: "sub-a", record_ids: ["g-new", "g-old"] }]);
    // Averaging would have produced 3 and hidden the problem entirely.
    assert.notEqual(gb.students[0].awarded, 3);
});

test("the total comes from the items, which is the working the teacher validated", () => {
    // A headline score that disagrees with its own items is a known case
    // (verifyGradesheet flags score_matches_items:false). The gradebook must
    // not quietly adopt the unvalidated number.
    const gb = buildGradebook([rec("g1", "sub-a", [{ q: "q1", a: 2, m: 5 }], undefined, 99)]);
    assert.equal(gb.students[0].awarded, 2, "items win over the headline score");
});

test("records that cannot be placed in a class are skipped, not guessed at", () => {
    const gb = buildGradebook([
        { file_id: "x", name: "grade:?", kind: "grade", created_at: "2026-08-23T10:00:00Z", meta: "{}" },
        { file_id: "y", name: "n", kind: "exam", created_at: "2026-08-23T10:00:00Z", meta: JSON.stringify({ submission_id: "sub-a" }) },
        { file_id: "z", name: "n", kind: "grade", created_at: "2026-08-23T10:00:00Z", meta: "not json" },
    ]);
    assert.deepEqual(gb.students, [], "no submission_id, or not a grade, means no row");
    assert.equal(gb.class_mean, null);
});

test("needs_attention finds the low outliers, and stays quiet when there are none", () => {
    const gb = buildGradebook([
        rec("g1", "sub-a", [{ q: "q1", a: 10, m: 10 }]),
        rec("g2", "sub-b", [{ q: "q1", a: 9, m: 10 }]),
        rec("g3", "sub-c", [{ q: "q1", a: 9, m: 10 }]),
        rec("g4", "sub-d", [{ q: "q1", a: 1, m: 10 }]),
    ]);
    assert.deepEqual(gb.needs_attention, ["sub-d"]);

    // A class where everyone scored identically has no outliers — a naive
    // "below the mean" test would flag nobody or everybody depending on ties.
    const flat = buildGradebook([
        rec("g1", "sub-a", [{ q: "q1", a: 5, m: 10 }]),
        rec("g2", "sub-b", [{ q: "q1", a: 5, m: 10 }]),
    ]);
    assert.deepEqual(flat.needs_attention, []);
});

test("the CSV opens correctly in Excel and keeps blanks blank", () => {
    const gb = buildGradebook([
        rec("g1", "sub-a", [{ q: "設問1", a: 4, m: 5 }, { q: "q2", a: 1, m: 5 }]),
        rec("g2", "sub-b", [{ q: "設問1", a: 5, m: 5 }]),
    ]);
    const csv = gradebookCsv(gb);

    assert.ok(csv.startsWith("﻿"), "UTF-8 BOM: without it Excel mojibakes Japanese");
    assert.ok(csv.includes("設問1"), "JA question ids survive");
    assert.ok(csv.includes("\r\n"), "CRLF line endings for Excel");

    const rows = csv.replace("﻿", "").trim().split("\r\n");
    assert.equal(rows[0], "submission_id,設問1,q2,total,max");
    assert.equal(rows[1], "sub-a,4,1,5,10");
    // sub-b was not graded on q2 → EMPTY cell, never 0.
    assert.equal(rows[2], "sub-b,5,,5,5");
});

test("a cell containing a comma or a quote cannot break the CSV", () => {
    const gb = buildGradebook([rec("g1", 'sub,"a"', [{ q: "q1", a: 1, m: 5 }])]);
    const line = gradebookCsv(gb).split("\r\n")[1];
    assert.equal(line, '"sub,""a""",1,1,5');
});

test("an empty gradebook is empty, not a crash or a zero class", () => {
    const gb = buildGradebook([]);
    assert.deepEqual(gb.students, []);
    assert.deepEqual(gb.questions, []);
    assert.equal(gb.class_mean, null, "no students means no mean — not 0");
    assert.ok(gradebookCsv(gb).includes("submission_id"));
});

// ── D-001: which lane served the class view ──────────────────────────────────
// The gradebook prefers edu_grades and falls back to file rows, producing
// IDENTICAL JSON either way — which is why "dual-write is proven live" had
// nothing to read for a whole release. These pin the reporting rule.

test("record source: any domain row means the domain table served the view", () => {
    assert.equal(gradebookRecordSource(1, 1), "edu_grades");
    assert.equal(gradebookRecordSource(5, 5), "edu_grades");
    // Domain rows win even if the fallback would also have had rows.
    assert.equal(gradebookRecordSource(1, 9), "edu_grades");
});

test("record source: grades served with no domain row are the fallback", () => {
    assert.equal(gradebookRecordSource(0, 3), "file_rows");
});

test("record source: an EMPTY class is 'empty', never 'file_rows'", () => {
    // The trap: a new namespace has no grades at all. Reporting "file_rows"
    // there would read as evidence that edu_grades is not the read path, and
    // would block D-001 on a namespace that has simply never been used.
    assert.equal(gradebookRecordSource(0, 0), "empty");
});
