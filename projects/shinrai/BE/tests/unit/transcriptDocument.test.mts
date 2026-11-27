/**
 * transcriptDocument.test.mts — every meeting transcript is also a Markdown document in Files.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * 2026-11-27: a meeting's transcript was a row Files hid, named `transcript:<meeting id>` — in the Brain, but nothing to
 * open, read or download.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-tdoc-"));
process.env.SHINRAI_DB_PATH = join(dir, "t.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
delete process.env.SHINRAI_BRAIN_URL; // no Brain: the document is written without one
process.env.SHINRAI_MEETING_FOLLOW_UP = "0"; // the next-meeting look has tests of its own (meetingFollowUp.test.mts); no model here

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { buildTranscriptIR, persistTranscriptBlob, loadTranscriptIR } = await import("../../src/lib/meetingTranscript.ts");
const { TRANSCRIPT_DOC_VERSION, fileSafeTitle, readableMeetingTitle, transcriptDocumentName, transcriptMarkdown, writeTranscriptDocument } = await import(
    "../../src/lib/transcriptDocument.ts"
);
const { catchUpTranscriptBrainIndex, transcriptIndexArgs, transcriptTitle } = await import("../../src/lib/transcriptBrainIndex.ts");

const T = "tenant-tdoc";
const ZONE = "Asia/Kolkata";
const h = () => getDb().open(T, "corporate");
const SEGMENTS = [
    { start: 0, end: 4, speaker: "S1", text: "Thanks for joining." },
    { start: 4, end: 9, speaker: "S1", text: "Let us go through the plan." },
    { start: 9, end: 15, speaker: "S2", text: "Sounds good.\n# not a heading" },
    { start: 3725, end: 3730, speaker: "S1", text: "See you next Tuesday at 3 pm." },
];

function transcriptRow(id: string, meetingId: string, extra: Record<string, unknown> = {}, segments = SEGMENTS) {
    const ir = buildTranscriptIR({ meetingId, language: "en", duration_s: 3730, diarization: "pyannote", asr_model: "whisper", speakers: ["S1", "S2"], segments, full_text: "" });
    const meta = persistTranscriptBlob(T, "corporate", id, ir);
    h().insertFile({ file_id: id, name: `transcript:${meetingId}`, kind: "transcript", folder: "/transcripts", size_bytes: 10, meta: JSON.stringify({ ...meta, title: "orion-review", brain: "indexed", ...extra }) });
}

test("the Markdown: a header, then one paragraph per turn with its time and speaker; nothing in a line can start a new one", () => {
    const md = transcriptMarkdown({ title: "Orion review", at: "2026-11-26T13:00:00Z", language: "en", duration_s: 3730, segments: SEGMENTS, names: { S1: "Ansh" }, zone: ZONE });
    const lines = md.split("\n");
    assert.equal(lines[0], "# Orion review — transcript");
    assert.match(md, /- \*\*Date:\*\* Thursday,? 26 Nov 2026,? 18:30/);
    assert.match(md, /- \*\*Length:\*\* about 62 min/);
    assert.match(md, /- \*\*Speakers:\*\* Ansh, S2/);
    assert.ok(lines.includes("**[0:00] Ansh:** Thanks for joining. Let us go through the plan."), "one speaker's lines are one paragraph");
    assert.ok(lines.includes("**[0:09] S2:** Sounds good. # not a heading"));
    assert.ok(lines.includes("**[1:02:05] Ansh:** See you next Tuesday at 3 pm."), "past an hour the time has hours");
    assert.ok(!lines.some((l) => l.startsWith("# not")));
});

test("Japanese transcripts get Japanese labels; an empty transcript says so", () => {
    const md = transcriptMarkdown({ title: "定例", at: "2026-11-26T01:00:00Z", language: "ja", duration_s: 60, segments: [{ start: 0, end: 2, speaker: "S1", text: "よろしくお願いします。" }], names: {}, zone: "Asia/Tokyo" });
    assert.match(md, /^# 定例 — 文字起こし/);
    assert.match(md, /- \*\*日時:\*\* 2026年11月26日/);
    assert.match(md, /- \*\*話者:\*\* S1/);
    const empty = transcriptMarkdown({ title: "x", at: "2026-11-26T01:00:00Z", language: "en", duration_s: 0, segments: [], names: {}, zone: ZONE });
    assert.match(empty, /\(nothing was said\)/);
});

test("the file name is the title, the kind and the day; nothing a file name cannot hold", () => {
    assert.equal(transcriptDocumentName("Orion review", "2026-11-26T13:00:00Z", "en", ZONE), "Orion review — transcript (26 Nov 2026).md");
    assert.equal(transcriptDocumentName("定例", "2026-11-26T01:00:00Z", "ja", "Asia/Tokyo"), "定例 — 文字起こし（2026年11月26日）.md");
    assert.equal(fileSafeTitle('a/b\\c:d*e?"f<g>h|i\nj'), "a b c d e f g h i j");
    assert.equal(fileSafeTitle("   "), "Meeting");
});

test("a transcript row gets its document: the .md original, a readable name, and Files' fields; unchanged text is not rewritten", () => {
    transcriptRow("transcript_a1", "adhoc-1");
    assert.equal(writeTranscriptDocument(T, "corporate", "transcript_a1", ZONE), "written");
    const row = h().getFile("transcript_a1")!;
    const meta = JSON.parse(row.meta);
    assert.match(row.name, /^orion-review — transcript \(\d{1,2} \w{3} \d{4}\)\.md$/);
    assert.equal(meta.blob_ext, ".md");
    assert.equal(meta.status, "done");
    assert.equal(meta.transcript_blob_ext, ".json", "the transcript itself is still stored");
    const md = readFileSync(join(dir, "blobs", T, "corporate", "transcript_a1.md"), "utf8");
    assert.match(md, /\*\*\[0:00\] S1:\*\* Thanks for joining\./);
    assert.equal(row.size_bytes, Buffer.byteLength(md));
    assert.equal(writeTranscriptDocument(T, "corporate", "transcript_a1", ZONE), "unchanged");
});

test("renaming a speaker rewrites the document; a transcript set aside or missing gets none", () => {
    transcriptRow("transcript_b1", "adhoc-2");
    writeTranscriptDocument(T, "corporate", "transcript_b1", ZONE);
    const meta = JSON.parse(h().getFile("transcript_b1")!.meta);
    const ir = loadTranscriptIR(T, "corporate", meta)!;
    ir.speaker_overrides.S1 = { display_name: "Sato" };
    persistTranscriptBlob(T, "corporate", "transcript_b1", ir);
    assert.equal(writeTranscriptDocument(T, "corporate", "transcript_b1", ZONE), "written");
    assert.match(readFileSync(join(dir, "blobs", T, "corporate", "transcript_b1.md"), "utf8"), /\*\*\[0:00\] Sato:\*\*/);
    transcriptRow("transcript_c1", "adhoc-3", { superseded: true });
    assert.equal(writeTranscriptDocument(T, "corporate", "transcript_c1", ZONE), "nothing");
    assert.equal(existsSync(join(dir, "blobs", T, "corporate", "transcript_c1.md")), false);
    assert.equal(writeTranscriptDocument(T, "corporate", "no_such_row", ZONE), "nothing");
});

test("a scheduled meeting's document is named after its calendar event", () => {
    const now = new Date().toISOString();
    h().upsertCalendarEvent({ event_id: "ev-weekly", cal_id: "primary", title: "Weekly sync with Lyzr", starts_at: now, ends_at: now, location: "", origin: "google" });
    transcriptRow("transcript_d1", "ev-weekly");
    writeTranscriptDocument(T, "corporate", "transcript_d1", ZONE);
    assert.match(h().getFile("transcript_d1")!.name, /^Weekly sync with Lyzr — transcript/);
});

test("the catch-up gives transcripts made before this their document, even ones the Brain already holds", async () => {
    transcriptRow("transcript_e1", "adhoc-5", { brain: "indexed" });
    await catchUpTranscriptBrainIndex();
    assert.equal(JSON.parse(h().getFile("transcript_e1")!.meta).blob_ext, ".md");
    assert.equal(existsSync(join(dir, "blobs", T, "corporate", "transcript_e1.md")), true);
});

test("a Meet recording with no calendar event is called Google Meet <code>; any other name is kept as it is", () => {
    // 2026-11-27: "meet-tcg-jbwk-bqv-2026-11-23 — transcript (23 Nov 2026).md", and the follow-up's title came from it.
    assert.equal(readableMeetingTitle("meet-tcg-jbwk-bqv-2026-11-23"), "Google Meet tcg-jbwk-bqv");
    assert.equal(readableMeetingTitle("gmeet-tcg-jbwk-bqv-2026-11-23"), "Google Meet tcg-jbwk-bqv");
    for (const kept of ["orion-review", "meet-weekly", "meet-tcg-jbwk-bqv", "meet-tcg-jbwk-bqv-2026-11-23x", "Weekly sync"]) {
        assert.equal(readableMeetingTitle(kept), kept);
    }
    transcriptRow("transcript_f1", "gmeet-tcg-jbwk-bqv-2026-11-23", { title: "meet-tcg-jbwk-bqv-2026-11-23" });
    writeTranscriptDocument(T, "corporate", "transcript_f1", ZONE);
    assert.match(h().getFile("transcript_f1")!.name, /^Google Meet tcg-jbwk-bqv — transcript \(/);
});

test("the Brain copy is named after the same meeting as the document, so a citation and the document it opens agree", () => {
    const now = new Date().toISOString();
    h().upsertCalendarEvent({ event_id: "ev-test", cal_id: "primary", title: "meeting test", starts_at: now, ends_at: now, location: "", origin: "google" });
    transcriptRow("transcript_g1", "ev-test", { title: "recording-1793339589309" });
    const row = h().getFile("transcript_g1")!;
    assert.equal(transcriptIndexArgs(T, "corporate", row)!.title, "Meeting transcript: meeting test");
    assert.equal(transcriptTitle(row, { title: "recording-1793339589309" }, "meeting"), "Meeting transcript: recording-1793339589309");
    assert.equal(transcriptTitle({ name: "call.m4a" }, {}, "audio", "meeting test"), "call.m4a");
});

test("a document written under an older version is written again by the catch-up; a current one is not listed", async () => {
    transcriptRow("transcript_h1", "gmeet-abc-defg-hij-2026-11-23", { title: "meet-abc-defg-hij-2026-11-23" });
    writeTranscriptDocument(T, "corporate", "transcript_h1", ZONE);
    const current = h().getFile("transcript_h1")!;
    assert.equal(JSON.parse(current.meta).doc_version, TRANSCRIPT_DOC_VERSION);
    const listed = () => getDb().listTranscriptRowsWithoutDocument(TRANSCRIPT_DOC_VERSION).map((r) => r.file_id);
    assert.equal(listed().includes("transcript_h1"), false);
    // As written before versions: the old name, no doc_version.
    const meta = JSON.parse(current.meta);
    delete meta.doc_version;
    h().deleteFile("transcript_h1");
    h().insertFile({ ...current, name: "meet-abc-defg-hij-2026-11-23 — transcript (23 Nov 2026).md", meta: JSON.stringify(meta) });
    assert.equal(listed().includes("transcript_h1"), true);
    // Already named right, written before versions: written again all the same (its Brain copy's title may be old).
    transcriptRow("transcript_h2", "adhoc-h2");
    writeTranscriptDocument(T, "corporate", "transcript_h2", ZONE);
    const named = h().getFile("transcript_h2")!;
    const namedMeta = JSON.parse(named.meta);
    delete namedMeta.doc_version;
    h().deleteFile("transcript_h2");
    h().insertFile({ ...named, meta: JSON.stringify(namedMeta) });
    assert.equal(listed().includes("transcript_h2"), true);
    await catchUpTranscriptBrainIndex();
    assert.match(h().getFile("transcript_h1")!.name, /^Google Meet abc-defg-hij — transcript/);
    assert.equal(listed().includes("transcript_h1"), false);
    assert.equal(h().getFile("transcript_h2")!.name, named.name);
    assert.equal(listed().includes("transcript_h2"), false, "its version is written, so it is not listed again");
});

test.after(() => {
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
