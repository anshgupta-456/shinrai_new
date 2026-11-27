/**
 * transcript-brain.smoke.mjs — recordings and audio files reach the Brain even when the Brain is away when they
 * finish, and carry the speakers' real names once someone gives them.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Before: one index attempt the moment a transcription finished. A Brain outage at that moment lost the transcript
 * for good — and an audio file in Files was marked `done` before that attempt, so nothing even looked wrong. Real
 * routes (meeting upload, Files upload, speaker rename, delete), real store and blob store, a fake transcriber and
 * a fake GBrain on loopback.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-transcript-brain-"));
process.env.SHINRAI_DB_PATH = join(dir, "tx.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const JWT_SECRET = "t".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_TRANSCRIPT_BRAIN_CATCHUP = "0"; // the test drives the catch-up itself
for (const k of ["SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_FASTLANE_URL"]) delete process.env[k];
process.env.SHINRAI_MEETING_FOLLOW_UP = "0"; // indexing a meeting transcript also looks for a next meeting: no model here

// ── fake transcriber: a long recording (600 segments) for Files, a short two-speaker one for meetings ────────────
const LONG = Array.from({ length: 600 }, (_, i) => ({
    start: i * 3,
    end: i * 3 + 2.5,
    speaker: i % 2 ? "S2" : "S1",
    text: i === 599 ? "LAST-SEGMENT-MARKER the shipment leaves Kobe on Friday." : `line ${i} of the call.`,
}));
const asr = createServer(async (req, res) => {
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (req.method === "GET" && req.url === "/health") return send({ status: "ok" });
    if (req.method === "POST" && req.url === "/transcribe") {
        let body = "";
        for await (const c of req) body += c;
        const long = body.includes("long-call.m4a");
        const segments = long
            ? LONG
            : [
                  { start: 0, end: 4.1, speaker: "S1", text: "RENEWAL-MARKER the Kestrel renewal is approved at 6,180 yen." },
                  { start: 4.6, end: 7.5, speaker: "S2", text: "Legal signs on the 20th." },
              ];
        return send({
            language: "en",
            duration_s: segments.at(-1).end,
            model: "fake-whisper",
            diarization: "on",
            speakers: ["S1", "S2"],
            text: segments.map((s) => s.text).join(" "),
            segments,
        });
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => asr.listen(0, "127.0.0.1", r));
process.env.SHINRAI_ASR_URL = `http://127.0.0.1:${asr.address().port}`;

// ── fake GBrain: records /index, can be down ──────────────────────────────────────────────────────────────────
const brain = { down: false, slowMs: 0, indexed: [] };
const gbrain = createServer(async (req, res) => {
    let body = "";
    for await (const c of req) body += c;
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (brain.down) return send({ error: "embedder unavailable" }, 503);
    if (req.method === "POST" && req.url === "/index") {
        const p = JSON.parse(body);
        if (brain.slowMs) await new Promise((r) => setTimeout(r, brain.slowMs));
        brain.indexed.push(p);
        return send({ ok: true, chunks_indexed: p.chunks.length });
    }
    if (req.method === "POST" && req.url === "/delete") return send({ ok: true });
    send({ ok: true });
});
await new Promise((r) => gbrain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${gbrain.address().port}`;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { blobInfo } = await import("../src/lib/blobStore.ts");
const { buildApp } = await import("../src/app.ts");
const { catchUpTranscriptBrainIndex } = await import("../src/lib/transcriptBrainIndex.ts");

const TENANT = "tenant-tx-brain";
const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;
const auth = {
    Authorization: `Bearer ${jwt.sign({ sub: TENANT, scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" })}`,
    "x-shinrai-product": "corporate",
};
const ns = () => getDb().open(TENANT, "corporate");
const meta = (id) => JSON.parse(ns().getFile(id)?.meta || "{}");
const settle = async (pred, what) => {
    for (let i = 0; i < 400; i++) {
        if (pred()) return;
        await new Promise((r) => setTimeout(r, 25));
    }
    assert.fail(`timed out waiting for ${what}`);
};
const transcriptRowOf = (meetingId) => ns().listFiles().find((f) => f.kind === "transcript" && meta(f.file_id).meeting_id === meetingId);

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

let meetingTx;
await check("a meeting recorded while the Brain is down is kept pending, then lands on the catch-up", async () => {
    brain.down = true;
    const r = await fetch(`${BE}/agent/meetings/adhoc-workspace/audio?filename=kestrel-review.wav&lang=en`, {
        method: "POST",
        headers: { ...auth, "content-type": "audio/wav" },
        body: Buffer.from("FAKE-WAV"),
    });
    assert.equal(r.status, 202);
    // Written `pending` before its first attempt; wait for that attempt to be refused.
    await settle(() => transcriptRowOf("adhoc-workspace") && meta(transcriptRowOf("adhoc-workspace").file_id).brain_tries >= 1, "a refused attempt");
    meetingTx = transcriptRowOf("adhoc-workspace").file_id;
    assert.equal(brain.indexed.length, 0);
    assert.ok(meta(meetingTx).brain_retry_at, "the next try is scheduled");

    brain.down = false;
    const early = await catchUpTranscriptBrainIndex();
    assert.equal(early.indexed, 0, "not before its retry time");
    const later = await catchUpTranscriptBrainIndex({ now: Date.now() + 10 * 60_000 });
    assert.equal(later.indexed, 1);
    assert.equal(meta(meetingTx).brain, "indexed");
});

await check("the Brain document is titled after the recording and carries speakers and times", () => {
    const doc = brain.indexed.find((d) => d.document_id === meetingTx);
    assert.ok(doc, "indexed under the transcript's id");
    assert.equal(doc.title, "Meeting transcript: kestrel-review");
    assert.equal(doc.source_kind, "meeting_transcript");
    assert.match(doc.chunks[0].content, /^\[S1 0:00\] RENEWAL-MARKER/);
    assert.match(doc.chunks[0].content, /\n\[S2 0:04\] Legal signs/);
    assert.equal(doc.chunks[0].t_start, 0);
    assert.equal(doc.chunks[0].t_end, 7.5);
});

await check("renaming the speakers re-indexes the meeting with their names", async () => {
    const before = brain.indexed.length;
    const r = await fetch(`${BE}/agent/meetings/adhoc-workspace/speakers`, {
        method: "PATCH",
        headers: { ...auth, "content-type": "application/json" },
        body: JSON.stringify({ overrides: { S1: "Aiko Sato" } }),
    });
    assert.equal(r.status, 200);
    await settle(() => brain.indexed.length > before, "a re-index");
    const doc = brain.indexed.at(-1);
    assert.equal(doc.document_id, meetingTx);
    assert.match(doc.chunks[0].content, /^\[Aiko Sato 0:00\] RENEWAL-MARKER/);
    assert.match(doc.chunks[0].content, /\[S2 0:04\]/, "an unnamed speaker keeps its label");
    assert.equal(meta(meetingTx).title, "kestrel-review", "the rename keeps the row's own fields");
    await settle(() => meta(meetingTx).brain === "indexed", "indexed again");
});

await check("a rename that lands WHILE an index is running is not lost to the older names", async () => {
    brain.slowMs = 600;
    try {
        const before = brain.indexed.length;
        const first = fetch(`${BE}/agent/meetings/adhoc-workspace/speakers`, {
            method: "PATCH",
            headers: { ...auth, "content-type": "application/json" },
            body: JSON.stringify({ overrides: { S2: "Kenji Mori" } }),
        });
        await new Promise((r) => setTimeout(r, 150)); // the first re-index is now in flight
        const second = fetch(`${BE}/agent/meetings/adhoc-workspace/speakers`, {
            method: "PATCH",
            headers: { ...auth, "content-type": "application/json" },
            body: JSON.stringify({ overrides: { S2: "Kenji Mori-Tanaka" } }),
        });
        assert.equal((await first).status, 200);
        assert.equal((await second).status, 200);
        await settle(() => brain.indexed.length >= before + 2 && meta(meetingTx).brain === "indexed", "both renames indexed");
        await new Promise((r) => setTimeout(r, 700));
        const last = brain.indexed.filter((d) => d.document_id === meetingTx).at(-1);
        assert.match(last.chunks[0].content, /\[Kenji Mori-Tanaka 0:04\]/, "the Brain ends with the newest names");
    } finally {
        brain.slowMs = 0;
    }
});

let audioId;
await check("an audio file is NOT reported as in the Brain until it is; its whole transcript is kept", async () => {
    brain.down = true;
    const r = await fetch(`${BE}/agent/ingest?filename=long-call.m4a`, {
        method: "POST",
        headers: { ...auth, "content-type": "audio/mp4" },
        body: Buffer.from("FAKE-M4A long-call.m4a"),
    });
    assert.equal(r.status, 201);
    audioId = (await r.json()).file.file_id;
    await settle(() => meta(audioId).status === "done", "transcribed");
    await settle(() => meta(audioId).brain_tries >= 1, "a refused attempt");
    assert.equal(meta(audioId).brain, "pending");
    assert.equal(meta(audioId).segments.length, 500, "meta keeps a preview");
    assert.ok(meta(audioId).transcript_blob, "the whole transcript is stored");

    brain.down = false;
    const r2 = await catchUpTranscriptBrainIndex({ now: Date.now() + 10 * 60_000 });
    assert.equal(r2.indexed, 1);
    const doc = brain.indexed.at(-1);
    assert.equal(doc.document_id, audioId);
    assert.equal(doc.title, "long-call.m4a");
    assert.equal(doc.source_kind, "audio_transcript");
    assert.ok(
        doc.chunks.some((c) => c.content.includes("LAST-SEGMENT-MARKER")),
        "segment 600 reaches the Brain on a retry, not only the 500 kept in meta",
    );
    assert.equal(meta(audioId).brain, "indexed");
});

await check("a transcript from before this existed is indexed once, then left alone", async () => {
    const h = ns();
    h.insertFile({
        file_id: "file_legacy_audio",
        name: "old-call.mp3",
        kind: "recording",
        folder: "/",
        size_bytes: 1,
        meta: JSON.stringify({ status: "done", segments: [{ start: 0, end: 2, speaker: "S1", text: "LEGACY-MARKER hello" }] }),
    });
    const first = await catchUpTranscriptBrainIndex();
    assert.equal(first.indexed, 1);
    assert.ok(brain.indexed.at(-1).chunks[0].content.includes("LEGACY-MARKER"));
    const second = await catchUpTranscriptBrainIndex();
    assert.equal(second.indexed, 0);
});

await check("a transcript the Brain held under its recording's name is indexed again under its meeting's, once", async () => {
    // 2026-11-27: the Brain called the 31 Oct transcript "recording-1793339589309" while Files called it "meeting test".
    const h = ns();
    const now = new Date().toISOString();
    h.upsertCalendarEvent({ event_id: "ev-named", cal_id: "primary", title: "Quarterly plan", starts_at: now, ends_at: now, location: "", origin: "google" });
    h.insertFile({
        file_id: "transcript_named",
        name: "Quarterly plan — transcript (1 Nov 2026).md",
        kind: "transcript",
        folder: "/transcripts",
        size_bytes: 1,
        // As written before document versions: the Brain holds it, the document is there, no doc_version.
        meta: JSON.stringify({
            meeting_id: "ev-named",
            title: "recording-1793339589309",
            brain: "indexed",
            blob_ext: ".md",
            segments: [{ start: 0, end: 2, speaker: "S1", text: "NAMED-MARKER the plan" }],
        }),
    });
    const before = brain.indexed.length;
    await catchUpTranscriptBrainIndex();
    const docs = brain.indexed.slice(before).filter((d) => d.document_id === "transcript_named");
    assert.equal(docs.length, 1);
    assert.equal(docs[0].title, "Meeting transcript: Quarterly plan");
    const again = brain.indexed.length;
    await catchUpTranscriptBrainIndex();
    assert.equal(brain.indexed.length, again, "written under the current version: not again");
});

await check("a meeting's own recording row is never indexed — its transcript is", () => {
    const recordingIds = ns()
        .listFiles()
        .filter((f) => f.kind === "recording" && meta(f.file_id).meeting_id)
        .map((f) => f.file_id);
    assert.ok(recordingIds.length > 0);
    assert.ok(!brain.indexed.some((d) => recordingIds.includes(d.document_id)));
});

await check("deleting the audio file removes its stored transcript too", async () => {
    assert.ok(blobInfo(TENANT, "corporate", audioId, ".json"));
    const r = await fetch(`${BE}/agent/files/${audioId}`, { method: "DELETE", headers: auth });
    assert.equal(r.status, 204);
    assert.equal(blobInfo(TENANT, "corporate", audioId, ".json"), null);
});

server.close();
asr.close();
gbrain.close();
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ntranscript-brain.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ntranscript-brain.smoke: ALL GREEN");
process.exit(0);
