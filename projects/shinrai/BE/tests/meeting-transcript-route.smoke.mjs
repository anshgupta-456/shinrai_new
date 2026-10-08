/**
 * meeting-transcript-route.smoke.mjs — one meeting, one transcript, whichever way it was made.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Two handlers were registered for `GET /agent/meetings/:id/transcript`: the live-caption one first, and
 * the TranscriptIR (uploaded recording) one second. Express answers with the first, so the transcript of
 * every uploaded recording was unreachable at the documented path; the meeting looked empty there. Now the
 * route returns the recording's TranscriptIR when there is one, else the live-caption segments in the same
 * shape, with `source` saying which, and 404 when there is neither. Real routes, a fake transcriber.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-mtg-route-"));
process.env.SHINRAI_DB_PATH = join(dir, "mtg.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const JWT_SECRET = "m".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
for (const k of ["SHINRAI_BRAIN_URL", "SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_FASTLANE_URL", "SHINRAI_RESUME_INTERRUPTED"]) {
    delete process.env[k];
}

const asr = createServer(async (req, res) => {
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (req.method === "GET" && req.url === "/health") return send({ status: "ok" });
    if (req.method === "POST" && req.url === "/transcribe") {
        for await (const _ of req); // drain the upload
        return send({
            language: "en",
            duration_s: 6.5,
            model: "fake-whisper",
            diarization: "on",
            speakers: ["S1", "S2"],
            text: "RECORDING-MARKER the renewal is approved. Thank you.",
            segments: [
                { start: 0, end: 4.1, speaker: "S1", text: "RECORDING-MARKER the renewal is approved." },
                { start: 4.6, end: 6.5, speaker: "S2", text: "Thank you." },
            ],
        });
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => asr.listen(0, "127.0.0.1", r));
process.env.SHINRAI_ASR_URL = `http://127.0.0.1:${asr.address().port}`;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { TRANSCRIPT_IR_SCHEMA } = await import("../src/lib/meetingTranscript.ts");
const { buildApp } = await import("../src/app.ts");

const TENANT = "tenant-mtg-route";
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;
const headers = (product) => ({
    Authorization: `Bearer ${jwt.sign({ sub: TENANT, scope: `shinrai:ops:${product}` }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" })}`,
    "x-shinrai-product": product,
});
const transcript = async (meetingId, product = "corporate") => {
    const r = await fetch(`${BE}/agent/meetings/${meetingId}/transcript`, { headers: headers(product) });
    return { status: r.status, body: await r.json() };
};
const live = (meetingId, rows) => {
    const ns = getDb().open(TENANT, "corporate");
    rows.forEach(([start, end, speaker, text], i) =>
        ns.insertTranscriptSegment({ meeting_id: meetingId, segment_id: `${meetingId}-${i}`, text, start_time: start, end_time: end, speaker_id: speaker, engine: "live-test" }),
    );
};
async function upload(meetingId) {
    const r = await fetch(`${BE}/agent/meetings/${meetingId}/audio?filename=call.wav&lang=en`, {
        method: "POST",
        headers: { ...headers("corporate"), "content-type": "audio/wav" },
        body: Buffer.from("FAKE-WAV"),
    });
    assert.equal(r.status, 202);
    const id = (await r.json()).recording.file_id;
    const ns = getDb().open(TENANT, "corporate");
    for (let i = 0; i < 200; i++) {
        if (JSON.parse(ns.getFile(id)?.meta || "{}").status === "done") return;
        await new Promise((res) => setTimeout(res, 25));
    }
    assert.fail("the recording never finished transcribing");
}

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("meeting-transcript-route.smoke");

await check("a meeting with only live captions returns them, in the transcript shape, marked as live", async () => {
    live("mtg-live", [
        [0, 2.5, "S1", "LIVE-MARKER good morning."],
        [3, 5, null, "Shall we start?"],
    ]);
    const { status, body } = await transcript("mtg-live");
    assert.equal(status, 200);
    assert.equal(body.source, "live_captions");
    assert.equal(body.schema_version, TRANSCRIPT_IR_SCHEMA);
    assert.equal(body.meeting_id, "mtg-live");
    assert.deepEqual(
        body.segments.map((s) => [s.start, s.end, s.speaker, s.text]),
        [
            [0, 2.5, "S1", "LIVE-MARKER good morning."],
            [3, 5, "UNKNOWN", "Shall we start?"],
        ],
    );
    assert.deepEqual(body.speakers, ["S1"], "an unattributed segment invents no speaker");
    assert.equal(body.duration_s, 5);
    assert.ok(body.full_text.includes("LIVE-MARKER"));
});

await check("an uploaded recording's transcript is reachable (the live handler used to answer instead)", async () => {
    await upload("mtg-rec");
    const { status, body } = await transcript("mtg-rec");
    assert.equal(status, 200, JSON.stringify(body));
    assert.equal(body.source, "recording");
    assert.equal(body.diarization, "on");
    assert.deepEqual(body.speakers, ["S1", "S2"]);
    assert.ok(body.segments.some((s) => s.text.includes("RECORDING-MARKER")));
});

await check("when a meeting has both, the recording's transcript is the one returned", async () => {
    live("mtg-both", [[0, 3, "S1", "LIVE-MARKER partial caption"]]);
    await upload("mtg-both");
    const { body } = await transcript("mtg-both");
    assert.equal(body.source, "recording");
    assert.ok(body.segments.some((s) => s.text.includes("RECORDING-MARKER")));
    assert.ok(!body.segments.some((s) => s.text.includes("LIVE-MARKER")));
});

await check("a meeting with neither is a 404", async () => {
    const { status, body } = await transcript("mtg-none");
    assert.equal(status, 404);
    assert.equal(body.error, "not_found");
});

await check("Education never sees a Corporate meeting's transcript", async () => {
    assert.equal((await transcript("mtg-live", "education")).status, 404);
    assert.equal((await transcript("mtg-rec", "education")).status, 404);
});

server.close();
asr.close();
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nmeeting-transcript-route.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nmeeting-transcript-route.smoke: ALL GREEN");
process.exit(0);
