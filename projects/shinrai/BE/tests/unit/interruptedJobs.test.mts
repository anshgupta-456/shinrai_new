/**
 * interruptedJobs.test.mts — which rows a restart left mid-job are run again, and which are failed
 * (src/lib/interruptedJobs.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The decision only: no db, blobs or network. tests/interrupted-jobs.smoke.mjs runs the real jobs against fake
 * services.
 */
import assert from "node:assert/strict";
import test from "node:test";
import {
    MAX_RESUMES,
    planResume,
    scheduleInterruptedJobRecovery,
    type InterruptedRow,
} from "../../src/lib/interruptedJobs.ts";

const STARTED = "2026-10-06T06:00:00.000Z";
const BEFORE = "2026-10-06T05:59:59.000Z";

const row = (meta: Record<string, unknown>, extra: Partial<InterruptedRow> = {}): InterruptedRow => ({
    tenant_id: "t1",
    product: "corporate",
    file_id: "file_1",
    name: "report.pdf",
    kind: "doc",
    folder: "/",
    created_at: BEFORE,
    meta: JSON.stringify(meta),
    ...extra,
});

test("a document stuck at any stage is parsed again from its stored original", () => {
    for (const status of ["processing", "parsing", "embedding"]) {
        assert.deepEqual(planResume(row({ status, blob_ext: ".pdf" }), STARTED), {
            lane: "document",
            blobExt: ".pdf",
            resumeCount: 1,
        });
    }
});

test("a meeting recording is transcribed again, in the language it was uploaded with", () => {
    const meta = { status: "transcribing", meeting_id: "mtg-1", blob_ext: ".wav" };
    assert.deepEqual(planResume(row({ ...meta, asr_language: "ja" }, { kind: "recording" }), STARTED), {
        lane: "meeting",
        meetingId: "mtg-1",
        language: "ja",
        blobExt: ".wav",
        resumeCount: 1,
    });
    // An upload from before the language was recorded: the transcriber detects it, as it would have then.
    const p = planResume(row(meta, { kind: "recording" }), STARTED);
    assert.equal(p.lane, "meeting");
    assert.equal(p.lane === "meeting" ? p.language : "unreachable", undefined);
});

test("an audio file uploaded to Files (no meeting) is transcribed again through the Files lane", () => {
    assert.deepEqual(planResume(row({ status: "transcribing", blob_ext: ".mp3" }, { kind: "recording" }), STARTED), {
        lane: "audio",
        blobExt: ".mp3",
        resumeCount: 1,
    });
});

test("a row this process created is left alone: its job is running now", () => {
    const meta = { status: "processing", blob_ext: ".pdf" };
    assert.deepEqual(planResume(row(meta, { created_at: STARTED }), STARTED), { lane: "leave" });
    assert.deepEqual(planResume(row(meta, { created_at: "2026-10-06T06:00:05.000Z" }), STARTED), { lane: "leave" });
});

test("a finished row is never touched", () => {
    for (const status of ["done", "failed", "transcribed", undefined]) {
        assert.deepEqual(planResume(row({ status, blob_ext: ".pdf" }), STARTED), { lane: "leave" });
    }
    assert.deepEqual(planResume(row({}, { meta: "not json" }), STARTED), { lane: "leave" });
});

test("without a stored original there is nothing to run again: it fails and says to upload again", () => {
    const p = planResume(row({ status: "parsing" }), STARTED);
    assert.equal(p.lane, "fail");
    assert.match(p.lane === "fail" ? p.reason : "", /restart.*upload it again/);
});

test(`a job already resumed ${MAX_RESUMES} times is failed, not run again`, () => {
    // One that takes the process down with it must not do so on every start.
    assert.deepEqual(
        planResume(row({ status: "processing", blob_ext: ".pdf", resume_count: MAX_RESUMES - 1 }), STARTED),
        { lane: "document", blobExt: ".pdf", resumeCount: MAX_RESUMES },
    );
    const p = planResume(row({ status: "processing", blob_ext: ".pdf", resume_count: MAX_RESUMES }), STARTED);
    assert.equal(p.lane, "fail");
    assert.match(p.lane === "fail" ? p.reason : "", /restart/);
});

test("the kill switch turns recovery off", () => {
    assert.equal(scheduleInterruptedJobRecovery(STARTED, { SHINRAI_RESUME_INTERRUPTED: "0" }), false);
});
