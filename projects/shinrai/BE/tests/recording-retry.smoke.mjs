/**
 * recording-retry.smoke.mjs — a recording that met an unavailable transcriber is run again, not lost.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Documents have been retried after a service outage since 2026-10-06 (document-retry.smoke.mjs). Recordings — a
 * meeting recording or an audio file in Files — failed for good on the same kind of error: one dropped connection or
 * one 500 from the transcriber lost a 20-minute meeting, with a reason nobody could act on. Now a failure that says
 * "the service was unavailable" (timeout, reset, refused, 5xx) is `retryable` with a `retry_at`, the retry sweep runs
 * the SAME job again from the stored original when it is due, and a file the transcriber read and refused (4xx) is
 * final. Real routes, the real sweep and store, a fake transcriber that fails on command.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-rec-retry-"));
process.env.SHINRAI_DB_PATH = join(dir, "rr.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const JWT_SECRET = "r".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_TRANSCRIPT_BRAIN_CATCHUP = "0";
for (const k of ["SHINRAI_BRAIN_URL", "SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_FASTLANE_URL"]) delete process.env[k];

// ── fake transcriber: a queue of behaviours, then healthy ─────────────────────────────────────────────────────────
const asr = { script: [], hits: [], languages: [] };
const server = createServer(async (req, res) => {
    let body = "";
    for await (const c of req) body += c.toString("latin1");
    if (req.method === "GET" && req.url === "/health") {
        res.writeHead(200).end("{}");
        return;
    }
    asr.hits.push(body.includes("long-call") ? "files" : "meeting");
    const lang = /name="language"\r\n\r\n(\w+)/.exec(body)?.[1] ?? "";
    asr.languages.push(lang);
    const step = asr.script.shift() ?? "ok";
    if (step === "reset") return req.socket.destroy(); // a dropped connection: no status at all
    if (step === "500" || step === "502") {
        res.writeHead(Number(step), { "content-type": "application/json" });
        res.end(JSON.stringify({ detail: "engine crashed" }));
        return;
    }
    if (step === "422") {
        res.writeHead(422, { "content-type": "application/json" });
        res.end(JSON.stringify({ detail: "unsupported audio" }));
        return;
    }
    res.writeHead(200, { "content-type": "application/json" });
    res.end(
        JSON.stringify({
            language: "en",
            duration_s: 6,
            model: "fake",
            diarization: "on",
            speakers: ["S1"],
            text: "RETRY-MARKER the shipment leaves on Friday.",
            segments: [{ start: 0, end: 6, speaker: "S1", text: "RETRY-MARKER the shipment leaves on Friday." }],
        }),
    );
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
process.env.SHINRAI_ASR_URL = `http://127.0.0.1:${server.address().port}`;
process.env.SHINRAI_ASR_BUSY_RETRY_MS = "20";

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { retryFailedJobs } = await import("../src/lib/interruptedJobs.ts");

const TENANT = "tenant-rec-retry";
const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${app.address().port}`;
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
const uploadFile = async (name) => {
    const r = await fetch(`${BE}/agent/ingest?filename=${name}`, {
        method: "POST",
        headers: { ...auth, "content-type": "audio/wav" },
        body: Buffer.from(`FAKE-WAV ${name}`),
    });
    assert.equal(r.status, 201);
    return (await r.json()).file.file_id;
};
const uploadMeeting = async (meetingId) => {
    const r = await fetch(`${BE}/agent/meetings/${meetingId}/audio?filename=standup.wav&lang=ja`, {
        method: "POST",
        headers: { ...auth, "content-type": "audio/wav" },
        body: Buffer.from("FAKE-WAV standup"),
    });
    assert.equal(r.status, 202);
    return (await r.json()).recording.file_id;
};
const later = (min) => Date.now() + min * 60_000;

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

let fileId;
await check("an audio file the transcriber could not take (500) is retryable, with a time", async () => {
    asr.script = ["500"];
    fileId = await uploadFile("long-call.wav");
    await settle(() => meta(fileId).status === "failed", "failed");
    const m = meta(fileId);
    assert.equal(m.retryable, true);
    assert.match(m.reason, /asr 500; retrying automatically/);
    assert.ok(Date.parse(m.retry_at) > Date.now() + 4 * 60_000, "about five minutes out");
    assert.ok(m.blob_ext, "the original is still stored — the retry needs it");
});

await check("the sweep leaves it alone until it is due", async () => {
    const r = await retryFailedJobs({ now: Date.now() });
    assert.equal(r.retried, 0);
    assert.equal(meta(fileId).status, "failed");
});

await check("when due, the sweep runs the SAME audio job again and it completes", async () => {
    const r = await retryFailedJobs({ now: later(6) });
    assert.equal(r.retried, 1);
    await settle(() => meta(fileId).status === "done", "done after the retry");
    const m = meta(fileId);
    assert.equal(m.retry_count, 1);
    assert.ok(m.transcript_blob, "the transcript is stored");
    assert.equal(m.segments[0].text.includes("RETRY-MARKER"), true);
    assert.notEqual(m.retryable, true);
});

await check("a dropped connection (no status at all) is retryable too", async () => {
    asr.script = ["reset"];
    const id = await uploadFile("long-call-2.wav");
    await settle(() => meta(id).status === "failed", "failed");
    assert.equal(meta(id).retryable, true);
    assert.ok(meta(id).reason.length > 0 && meta(id).reason.includes("retrying automatically"), meta(id).reason);
    await retryFailedJobs({ now: later(6) });
    await settle(() => meta(id).status === "done", "done");
});

await check("a file the transcriber READ and refused (422) is final, and the sweep never touches it", async () => {
    asr.script = ["422"];
    const id = await uploadFile("long-call-3.wav");
    await settle(() => meta(id).status === "failed", "failed");
    assert.notEqual(meta(id).retryable, true);
    assert.match(meta(id).reason, /asr 422/);
    const before = asr.hits.length;
    const r = await retryFailedJobs({ now: later(600) });
    assert.equal(r.retried, 0);
    assert.equal(asr.hits.length, before, "no request for a file that was refused");
});

await check("failing again waits longer: the second try is ten minutes out, not five", async () => {
    asr.script = ["502", "502"];
    const id = await uploadFile("long-call-4.wav");
    await settle(() => meta(id).status === "failed", "first failure");
    const firstGap = Date.parse(meta(id).retry_at) - Date.parse(meta(id).failed_at);
    await retryFailedJobs({ now: later(6) });
    await settle(() => meta(id).status === "failed" && meta(id).retry_count === 1, "second failure");
    const secondGap = Date.parse(meta(id).retry_at) - Date.parse(meta(id).failed_at);
    assert.equal(firstGap, 5 * 60_000);
    assert.equal(secondGap, 10 * 60_000);
    asr.script = [];
    await retryFailedJobs({ now: later(20) });
    await settle(() => meta(id).status === "done", "done on the third try");
});

await check("after the last try the row says it gave up, and is not run again", async () => {
    asr.script = ["500"];
    const id = await uploadFile("long-call-5.wav");
    await settle(() => meta(id).status === "failed", "failed");
    // 12 tries already behind it
    const row = ns().getFile(id);
    const current = meta(id); // read BEFORE the delete: the row is gone afterwards
    ns().deleteFile(id);
    ns().insertFile({ ...row, meta: JSON.stringify({ ...current, retry_count: 12, retry_at: new Date(Date.now() - 1000).toISOString() }) });
    const before = asr.hits.length;
    const r = await retryFailedJobs({ now: Date.now() });
    assert.equal(r.gave_up, 1);
    assert.equal(asr.hits.length, before);
    assert.match(meta(id).reason, /gave up after 12 attempts/);
    assert.equal(meta(id).retryable, false);
});

let recordingId;
await check("a MEETING recording that failed on the transcriber is retried with its meeting and language", async () => {
    asr.script = ["500"];
    asr.languages.length = 0;
    recordingId = await uploadMeeting("mtg-retry");
    await settle(() => meta(recordingId).status === "failed", "failed");
    const m = meta(recordingId);
    assert.equal(m.retryable, true);
    assert.equal(m.meeting_id, "mtg-retry");
    assert.equal(m.asr_language, "ja", "what was asked for is kept for the retry");
    asr.languages.length = 0;
    const r = await retryFailedJobs({ now: later(6) });
    assert.equal(r.retried, 1);
    await settle(() => meta(recordingId).status === "done", "done after the retry");
    assert.deepEqual(asr.languages, ["ja"], "the retry asks for the same language");
    const transcript = ns().listFiles().find((f) => f.kind === "transcript" && meta(f.file_id).meeting_id === "mtg-retry");
    assert.ok(transcript, "the meeting now has its transcript");
});

await check("a MEETING recording whose connection dropped is retryable too, and is not lost", async () => {
    asr.script = ["reset"];
    const id = await uploadMeeting("mtg-reset");
    await settle(() => meta(id).status === "failed", "failed");
    assert.equal(meta(id).retryable, true, meta(id).reason);
    assert.equal(meta(id).meeting_id, "mtg-reset");
    assert.match(meta(id).reason, /retrying automatically/);
    await retryFailedJobs({ now: later(6) });
    await settle(() => meta(id).status === "done", "done after the retry");
    assert.equal(meta(id).retry_count, 1, "the count survives the job's own rewrites of the row");
});

server.close();
app.close();
// Both planes: the retry sweep looks at the Factory plane too, and Windows refuses to delete an open SQLite file.
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nrecording-retry.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nrecording-retry.smoke: ALL GREEN");
process.exit(0);
