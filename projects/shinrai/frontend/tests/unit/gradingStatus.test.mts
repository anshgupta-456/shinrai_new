/**
 * gradingStatus.test.mts — chip order: graded > pending > grading > ungraded.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import {
    anySubmissionGrading,
    submissionStatus,
} from "../../src/lib/gradingStatus.ts";

const file = (id: string, meta: Record<string, unknown> = {}) => ({
    file_id: id,
    meta: JSON.stringify(meta),
});

test("a grade record wins over a still-running auto-grade", () => {
    assert.equal(
        submissionStatus(
            file("s1", { auto_grade: "running" }),
            [{ meta: JSON.stringify({ submission_id: "s1" }) }],
            [],
        ),
        "graded",
    );
});

test("a pending seal chip wins over ingest processing", () => {
    assert.equal(
        submissionStatus(
            file("s1", { status: "processing" }),
            [],
            [{ title: "Grade for s1", meta: JSON.stringify({ submission_id: "s1" }) }],
        ),
        "pending",
    );
});

test("ingest processing and auto_grade queued/running are Grading", () => {
    assert.equal(submissionStatus(file("s1", { status: "processing" }), [], []), "grading");
    assert.equal(submissionStatus(file("s1", { status: "parsing" }), [], []), "grading");
    assert.equal(submissionStatus(file("s1", { auto_grade: "queued" }), [], []), "grading");
    assert.equal(submissionStatus(file("s1", { auto_grade: "running" }), [], []), "grading");
});

test("settled ingest with no draft is ungraded so page-load autograde can pick it up", () => {
    assert.equal(submissionStatus(file("s1", { status: "done", auto_grade: "failed" }), [], []), "ungraded");
    assert.equal(submissionStatus(file("s1"), [], []), "ungraded");
});

test("anySubmissionGrading is true only while a row is actually grading", () => {
    assert.equal(anySubmissionGrading([file("s1", { auto_grade: "queued" })], [], []), true);
    assert.equal(anySubmissionGrading([file("s1")], [], []), false);
});
