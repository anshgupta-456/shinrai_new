/**
 * meeting_transcript_store.test.mts — the canonical-record contract (spec §23/§29).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The transcript is the meeting's source of truth, so:
 *   - segments read back in TIME order, not insertion order;
 *   - re-finalizing the same segment_id updates, never duplicates (reconnects);
 *   - unknown speaker/participant stay NULL — nothing is invented (§41);
 *   - the ns boundary holds: another tenant/product cannot see the transcript;
 *   - only 'final' status is representable — partials cannot be persisted.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { openTestPlanes } from "../../src/lib/nsDb.ts";

const dir = mkdtempSync(join(tmpdir(), "shinrai-transcript-"));
const planes = openTestPlanes(join(dir, "core.db"), join(dir, "factory.db"));
const corp = planes.core.open("tenant-corp-0001", "corporate");
const edu = planes.core.open("tenant-corp-0001", "education");
const other = planes.core.open("tenant-corp-0002", "corporate");

const MEETING = "meeting_alpha";

function seg(id: string, start: number, end: number, text: string) {
    return { meeting_id: MEETING, segment_id: id, text, start_time: start, end_time: end };
}

test("final segments read back in time order", () => {
    // Deliberately inserted out of order — a late-arriving final must still land
    // in the right place in the transcript.
    corp.insertTranscriptSegment(seg("seg_c", 20, 25, "third"));
    corp.insertTranscriptSegment(seg("seg_a", 0, 5, "first"));
    corp.insertTranscriptSegment(seg("seg_b", 10, 15, "second"));

    const rows = corp.listTranscriptSegments(MEETING);
    assert.deepEqual(rows.map((r) => r.text), ["first", "second", "third"]);
    assert.equal(rows[0].status, "final");
});

test("re-finalizing the same segment_id updates instead of duplicating", () => {
    const before = corp.listTranscriptSegments(MEETING).length;
    corp.insertTranscriptSegment(seg("seg_a", 0, 7, "first, corrected"));
    const rows = corp.listTranscriptSegments(MEETING);
    assert.equal(rows.length, before, "a replayed final must not create a second line");
    assert.equal(rows[0].text, "first, corrected");
    assert.equal(rows[0].end_time, 7, "the correction must win");
});

test("unknown speaker and participant stay null — never invented", () => {
    const row = corp.insertTranscriptSegment(seg("seg_unknown", 30, 31, "who said this"));
    assert.equal(row.speaker_id, null);
    assert.equal(row.participant_id, null);
});

test("a known speaker is preserved, and a later unknown does not erase it", () => {
    corp.insertTranscriptSegment({ ...seg("seg_spk", 40, 42, "hello"), speaker_id: "S2" });
    assert.equal(corp.getTranscriptSegment(MEETING, "seg_spk")?.speaker_id, "S2");
    // A re-final without diarization must not wipe an identity we already had.
    corp.insertTranscriptSegment(seg("seg_spk", 40, 43, "hello there"));
    const row = corp.getTranscriptSegment(MEETING, "seg_spk");
    assert.equal(row?.speaker_id, "S2", "a later unknown must not erase a known speaker");
    assert.equal(row?.text, "hello there");
});

/* ── the ns boundary (V1 authorization model, §51) ──────────────────────── */

test("another product in the same tenant cannot see the transcript", () => {
    assert.equal(edu.listTranscriptSegments(MEETING).length, 0, "Edu⟂Corp separation");
    assert.equal(edu.getTranscriptSegment(MEETING, "seg_a"), null);
});

test("another tenant cannot see the transcript", () => {
    assert.equal(other.listTranscriptSegments(MEETING).length, 0);
    assert.equal(other.getTranscriptSegment(MEETING, "seg_a"), null);
});

test("meetings are isolated from each other within one namespace", () => {
    corp.insertTranscriptSegment({
        meeting_id: "meeting_beta",
        segment_id: "seg_beta",
        text: "different meeting",
        start_time: 0,
        end_time: 1,
    });
    const alpha = corp.listTranscriptSegments(MEETING);
    assert.ok(!alpha.some((r) => r.text === "different meeting"));
    assert.equal(corp.listTranscriptSegments("meeting_beta").length, 1);
});

test("transcribed meetings are discoverable, newest first", () => {
    const meetings = corp.listTranscribedMeetings();
    const ids = meetings.map((m) => m.meeting_id);
    assert.ok(ids.includes(MEETING) && ids.includes("meeting_beta"));
    const alpha = meetings.find((m) => m.meeting_id === MEETING);
    assert.ok((alpha?.segments ?? 0) >= 4, "segment counts are reported");
});

test("only 'final' is representable — a partial cannot be persisted", () => {
    // status is CHECK-constrained to 'final'; the store has no way to hold a
    // partial caption, which is the guarantee §23 asks for.
    assert.throws(
        () =>
            (corp as unknown as { db: { prepare: (s: string) => { run: (...a: unknown[]) => void } } }).db
                ?.prepare?.(
                    `INSERT INTO meeting_transcript_segments
                       (tenant_id, product, meeting_id, segment_id, text, start_time, end_time, status, created_at)
                     VALUES ('tenant-corp-0001','corporate','m','s','x',0,1,'partial','now')`,
                )
                .run(),
        "the schema must refuse a non-final status",
    );
});
