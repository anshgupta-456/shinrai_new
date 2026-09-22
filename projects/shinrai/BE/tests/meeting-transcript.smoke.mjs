/**
 * meeting-transcript.smoke.mjs — M5 TranscriptIR blob dual-read + catalog facet.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-m5-tx-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");

const {
    buildTranscriptIR,
    persistTranscriptBlob,
    segmentsFromTranscriptMeta,
    loadTranscriptIR,
    META_PREVIEW_SEGMENTS,
    TRANSCRIPT_IR_SCHEMA,
} = await import("../src/lib/meetingTranscript.ts");
const { searchMeetingsFacet, touchMeetingCatalog } = await import("../src/lib/meetingCatalog.ts");
const { executeMeetingMinutesWriteback } = await import("../src/lib/recordExecutors.ts");
const { getDb } = await import("../src/db/shinraiDb.ts");
const {
    openLocalChatStore,
    openMirrorStore,
    resetLocalChatStoreCacheForTests,
} = await import("../src/lib/localFirst/index.ts");

resetLocalChatStoreCacheForTests();

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("meeting-transcript.smoke (M5)");

const many = Array.from({ length: 120 }, (_, i) => ({
    start: i,
    end: i + 1,
    speaker: i % 2 === 0 ? "SPEAKER_00" : "SPEAKER_01",
    text: `seg ${i} ` + "あ".repeat(20),
}));

check("buildTranscriptIR schema + segment_ids", () => {
    const ir = buildTranscriptIR({
        meetingId: "mtg_m5",
        language: "ja",
        duration_s: 120,
        diarization: "on",
        asr_model: "kotoba+fw",
        speakers: ["SPEAKER_00", "SPEAKER_01"],
        segments: many,
        full_text: many.map((s) => s.text).join("\n"),
    });
    assert.equal(ir.schema_version, TRANSCRIPT_IR_SCHEMA);
    assert.equal(ir.segments.length, 120);
    assert.equal(ir.segments[0].segment_id, "seg_00001");
    assert.equal(ir.speaker_model, "sherpa-onnx");
});

check("persist blob + dual-read prefers full blob over preview", () => {
    const ir = buildTranscriptIR({
        meetingId: "mtg_m5",
        language: "ja",
        duration_s: 120,
        diarization: "on",
        asr_model: "kotoba+fw",
        speakers: ["SPEAKER_00", "SPEAKER_01"],
        segments: many,
        full_text: "full",
    });
    const meta = persistTranscriptBlob("tenant-m5", "corporate", "transcript_m5blob01", ir);
    assert.equal(meta.segment_count, 120);
    assert.equal(meta.segments.length, META_PREVIEW_SEGMENTS);
    assert.ok(meta.transcript_blob);
    assert.ok(meta.transcript_content_hash.length === 64);

    const loaded = loadTranscriptIR("tenant-m5", "corporate", meta);
    assert.ok(loaded);
    assert.equal(loaded.segments.length, 120);

    const segs = segmentsFromTranscriptMeta("tenant-m5", "corporate", meta);
    assert.ok(segs);
    assert.equal(segs.length, 120);
});

check("legacy inline meta still dual-reads", () => {
    const segs = segmentsFromTranscriptMeta("tenant-m5", "corporate", {
        meeting_id: "legacy",
        segments: [{ start: 0, end: 1, speaker: "A", text: "hi" }],
    });
    assert.equal(segs?.length, 1);
    assert.equal(segs[0].text, "hi");
});

check("searchMeetingsFacet local-first by title", () => {
    touchMeetingCatalog({
        tenant: "tenant-m5",
        product: "corporate",
        meetingId: "mtg_standup",
        title: "Weekly Standup JA",
        status: "transcribed",
        has_transcript: true,
    });
    const hits = searchMeetingsFacet({
        tenant: "tenant-m5",
        product: "corporate",
        query: "standup",
        limit: 5,
    });
    assert.equal(hits.length, 1);
    assert.equal(hits[0].meeting_id, "mtg_standup");
    assert.equal(hits[0].has_transcript, true);
});

check("minutes writeback stamps committed_at", () => {
    executeMeetingMinutesWriteback({
        tenant_id: "tenant-m5",
        product: "corporate",
        body: JSON.stringify({ meeting_id: "mtg_standup", minutes_md: "# ok" }),
    });
    // Read the plane the EXECUTOR writes to. This suite sets
    // SHINRAI_LOCAL_FIRST=1, and executeMeetingMinutesWriteback persists through
    // openMirrorStore — which routes non-factory products to the local catalog,
    // not getDb(). Reading getDb() here looked in the wrong database and the
    // check failed even though the writeback had worked (the very next check,
    // which already reads openLocalChatStore, passed throughout).
    const rows = openMirrorStore("tenant-m5", "corporate")
        .listFiles()
        .filter((f) => f.kind === "minutes");
    assert.ok(rows.length >= 1);
    const meta = JSON.parse(rows[rows.length - 1].meta);
    assert.ok(typeof meta.committed_at === "string" && meta.committed_at.includes("T"));
});

check("catalog has_minutes after writeback touch", () => {
    const row = openLocalChatStore("tenant-m5", "corporate").getMeeting("mtg_standup");
    assert.ok(row);
    assert.equal(row.has_minutes, 1);
});

getDb().close();
resetLocalChatStoreCacheForTests();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* Windows may keep WAL briefly; assertions already passed */
}

if (failures) {
    console.error(`FAIL ${failures}`);
    process.exit(1);
}
console.log("OK meeting-transcript.smoke 6/6");
