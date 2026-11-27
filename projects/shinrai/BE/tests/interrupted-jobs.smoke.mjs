/**
 * interrupted-jobs.smoke.mjs — a restart no longer strands an upload or a transcription (src/lib/interruptedJobs.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Parsing a document and transcribing a recording run after the upload has answered; the file row says
 * `processing` / `parsing` / `embedding` / `transcribing` until the job finishes. On 2026-10-06 a reboot left a
 * recording `transcribing` with nothing running, for good. This seeds the rows a restart leaves behind and runs the
 * startup recovery with the REAL ingest and meetings jobs against a fake parser, Brain and transcriber on loopback
 * (no models, no network). It checks that each row is run again from its stored original and finishes; that the
 * transcriber is waited for, given one recording at a time, and a busy answer from it waited out (after a
 * Core-only restart it can still be finishing what the dead process sent); that every resumed job is counted
 * before it can crash anything; that rows which cannot be run again fail with the reason; that a row the new
 * process created, and a finished one, are left alone; that the factory plane is covered and a row on the wrong
 * plane never is; that a later restart runs only what is still unfinished; and that a meeting upload records its
 * language so a resume can use it.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-resume-"));
process.env.SHINRAI_DB_PATH = join(dir, "resume.db"); // blobs and the factory plane live beside it
process.env.SHINRAI_LOCAL_FIRST = "0";
const JWT_SECRET = "r".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
// Anything that would send a document to a model, move a plane or switch recovery off must not leak in.
for (const k of [
    "SHINRAI_FACTORY_DB_PATH",
    "SHINRAI_FACTORY_BRAIN_URL",
    "SHINRAI_INGEST_CONTEXTUAL_PREFIX",
    "SHINRAI_INGEST_IDENTITY_LLM",
    "SHINRAI_FASTLANE_URL",
    "SHINRAI_UNLIMITED_OCR_URL",
    "SIL_PRODUCT_OCR_URL",
    "SHINRAI_QWEN9B_DOC_URL",
    "SHINRAI_RESUME_INTERRUPTED",
]) {
    delete process.env[k];
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function readBody(req) {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    return Buffer.concat(chunks);
}
const field = (text, name) => new RegExp(`name="${name}"\\r\\n\\r\\n([^\\r]*)`).exec(text)?.[1] ?? null;
const fileText = (text) => {
    const start = text.indexOf("\r\n\r\n", text.indexOf('name="file"')) + 4;
    return text.slice(start, text.indexOf("\r\n--", start));
};
const reply = (res, obj, code = 200) => {
    res.writeHead(code, { "content-type": "application/json" });
    res.end(JSON.stringify(obj));
};

// ── fixtures: what a restart leaves behind ───────────────────────────────────
const TENANT = "tenant-resume";
const PAST = "2026-10-06T05:00:00.000Z";
const FIX = [
    { id: "file_resume_doc", product: "corporate", name: "quasar9-terms.md", kind: "doc", status: "processing", blob: ".md", body: "RESUME-DOC-MARKER the Quasar-9 warranty runs 18 months." },
    { id: "file_resume_fact", product: "factory", name: "bracket-spec.txt", kind: "doc", status: "embedding", blob: ".txt", body: "FACTORY-RESUME-MARKER bracket t3.2 SPHC" },
    { id: "file_resume_noblob", product: "corporate", name: "never-stored.md", kind: "doc", status: "parsing" },
    { id: "file_resume_gone", product: "corporate", name: "gone.md", kind: "doc", status: "processing", meta: { blob_ext: ".md" } }, // its original was deleted
    { id: "file_resume_spent", product: "corporate", name: "poison.md", kind: "doc", status: "processing", meta: { resume_count: 2 }, blob: ".md", body: "POISON-MARKER" },
    { id: "file_resume_new", product: "corporate", name: "fresh.md", kind: "doc", status: "processing", blob: ".md", body: "FRESH-MARKER", fresh: true },
    { id: "file_resume_done", product: "corporate", name: "finished.md", kind: "doc", status: "done", meta: { chunks_indexed: 3 }, blob: ".md", body: "DONE-MARKER" },
    { id: "recording_resume_mtg", product: "corporate", name: "standup.wav", kind: "recording", folder: "/recordings", status: "transcribing", meta: { meeting_id: "mtg-resume-1", asr_language: "ja" }, blob: ".wav", body: "FAKE-WAV-STANDUP" },
    { id: "file_resume_audio", product: "corporate", name: "voice-memo.mp3", kind: "recording", status: "transcribing", blob: ".mp3", body: "FAKE-MP3-MEMO" },
];
const fixture = (id) => FIX.find((f) => f.id === id);

// ── fake ingest sidecar + Brain (one server), fake transcriber (another) ─────
let store = null; // set after the imports; the fakes read rows from it
const parsed = []; // every POST /ingest, with the row as the job left it when it called
const indexed = []; // every POST /index
const docFake = createServer(async (req, res) => {
    if (req.method === "GET" && req.url === "/health") return reply(res, { status: "healthy" });
    if (req.method === "POST" && req.url === "/ingest") {
        const text = (await readBody(req)).toString("utf8");
        const filename = /filename="([^"]+)"/.exec(text)?.[1] ?? "";
        const product = field(text, "product");
        const f = FIX.find((x) => x.name === filename);
        const row = f && store ? store(product).getFile(f.id) : null;
        const body = fileText(text);
        parsed.push({ filename, tenant: field(text, "tenant_id"), product, body, rowMeta: row ? JSON.parse(row.meta) : null });
        return reply(res, {
            source_kind: "text", // not office / image: no vision-enrichment pass is queued
            page_count: 1,
            ocr_used: false,
            chunks: [{ index: 0, content: body, char_start: 0, char_end: body.length, page_start: 1, page_end: 1 }],
            regions: [],
        });
    }
    if (req.method === "POST" && req.url === "/index") {
        const payload = JSON.parse((await readBody(req)).toString("utf8"));
        indexed.push(payload);
        return reply(res, { ok: true, chunks_indexed: payload.chunks.length });
    }
    reply(res, { error: "unknown" }, 404);
});

let asrStarting = 2; // the first health probes fail: the transcriber is still loading its models
let asrReadyAt = 0;
let inFlight = 0;
let maxInFlight = 0;
const transcribed = []; // every POST /transcribe the fake accepted
// Still finishing what the dead process sent: the first attempt at each recording is refused, as the real
// transcriber refuses a newcomer it cannot admit within SHINRAI_ASR_ADMIT_TIMEOUT_S. One per lane: the
// meetings job and the Files audio job each send their own request.
const busyFor = new Set(["standup.wav", "voice-memo.mp3"]);
const busyAnswers = []; // filenames refused with 503
const asrFake = createServer(async (req, res) => {
    if (req.method === "GET" && req.url === "/health") {
        if (asrStarting > 0) {
            asrStarting -= 1;
            return reply(res, { status: "loading" }, 503);
        }
        asrReadyAt ||= Date.now();
        return reply(res, { status: "ok" });
    }
    if (req.method === "POST" && req.url === "/transcribe") {
        const text = (await readBody(req)).toString("utf8");
        const filename = /filename="([^"]+)"/.exec(text)?.[1] ?? "";
        if (busyFor.delete(filename)) {
            busyAnswers.push(filename);
            return reply(res, { error: { en: "transcription capacity reached — retry shortly", ja: "上限" } }, 503);
        }
        inFlight += 1;
        maxInFlight = Math.max(maxInFlight, inFlight);
        try {
            const language = field(text, "language");
            const product = field(text, "product");
            const f = FIX.find((x) => x.name === filename);
            const row = f && store ? store(product).getFile(f.id) : null;
            transcribed.push({
                filename,
                language,
                product,
                body: fileText(text),
                at: Date.now(),
                rowMeta: row ? JSON.parse(row.meta) : null,
            });
            await sleep(150); // a real transcription takes a while; a second one sent in parallel would overlap
            const said = `transcript of ${filename}`;
            return reply(res, {
                language: language ?? "en",
                duration_s: 3.2,
                model: "fake-whisper",
                diarization: "none",
                speakers: ["S1"],
                text: said,
                segments: [{ start: 0, end: 3.2, text: said, speaker: "S1" }],
            });
        } finally {
            inFlight -= 1;
        }
    }
    reply(res, { error: "unknown" }, 404);
});

await new Promise((r) => docFake.listen(0, "127.0.0.1", r));
await new Promise((r) => asrFake.listen(0, "127.0.0.1", r));
const docBase = `http://127.0.0.1:${docFake.address().port}`;
process.env.SHINRAI_INGEST_URL = docBase; // read when a job runs; set BEFORE the imports below anyway
process.env.SHINRAI_BRAIN_URL = docBase;
process.env.SHINRAI_ASR_URL = `http://127.0.0.1:${asrFake.address().port}`;
process.env.SHINRAI_ASR_BUSY_RETRY_MS = "50"; // the real default waits 5 s between attempts

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { openMirrorStore } = await import("../src/lib/localFirst/index.ts");
const { putBlob } = await import("../src/lib/blobStore.ts");
const { resumeInterruptedJobs } = await import("../src/lib/interruptedJobs.ts");
const { buildApp } = await import("../src/app.ts");
store = (product) => openMirrorStore(TENANT, product);

// ── helpers ──────────────────────────────────────────────────────────────────
const metaOf = (id) => {
    const r = store(fixture(id)?.product ?? "corporate").getFile(id);
    return r ? JSON.parse(r.meta || "{}") : undefined;
};
const parsedNamed = (name) => parsed.filter((p) => p.filename === name);
async function until(cond, what, ms = 15_000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await sleep(40);
    }
    assert.fail(`timed out waiting for: ${what}`);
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

// ── the restart ──────────────────────────────────────────────────────────────
const startedAt = new Date().toISOString(); // the new process starts here
for (const f of FIX) {
    if (f.blob) putBlob(TENANT, f.product, f.id, f.blob, Buffer.from(f.body, "utf8"));
    store(f.product).insertFile({
        file_id: f.id,
        name: f.name,
        kind: f.kind,
        folder: f.folder ?? "/",
        size_bytes: (f.body ?? "").length,
        created_at: f.fresh ? new Date().toISOString() : PAST,
        meta: JSON.stringify({ status: f.status, ...(f.blob ? { blob_ext: f.blob } : {}), ...(f.meta ?? {}) }),
    });
}
// A row on the wrong plane (a Factory row in the Core database, a Corporate row in the Factory one) is what
// a pre-split database can hold; open() refuses such a namespace, so recovery must never pick one up.
const Database = require("better-sqlite3");
for (const [path, product, id] of [
    [process.env.SHINRAI_DB_PATH, "factory", "file_wrong_plane_core"],
    [join(dir, "factory", "shinrai.db"), "corporate", "file_wrong_plane_fact"],
]) {
    const raw = new Database(path);
    raw.prepare(
        `INSERT INTO files (file_id, tenant_id, product, name, kind, folder, size_bytes, created_at, meta)
         VALUES (?, ?, ?, ?, 'doc', '/', 1, ?, ?)`,
    ).run(id, TENANT, product, `${id}.md`, PAST, JSON.stringify({ status: "processing", blob_ext: ".md" }));
    raw.close();
}
const READY = { readyPollMs: 40, readyTimeoutMs: 10_000 };

console.log("interrupted-jobs.smoke");
let report;
await check("startup finds every row a job was still working on, and says what it did with each", async () => {
    report = await resumeInterruptedJobs({ startedAt, ...READY });
    // 8 in-progress rows (not the finished one, not the two on the wrong plane): 4 run again, 3 failed,
    // 1 created by this process
    assert.deepEqual(report, { found: 8, resumed: 4, failed: 3, left: 1 });
});

await check("a document a restart cut off is parsed again from its stored original and reaches done", async () => {
    await until(() => metaOf("file_resume_doc")?.status === "done", "the corporate document reaches done");
    const calls = parsedNamed("quasar9-terms.md");
    assert.equal(calls.length, 1, "parsed exactly once");
    assert.equal(calls[0].body, fixture("file_resume_doc").body, "from the stored original");
    assert.equal(calls[0].tenant, TENANT);
    assert.equal(calls[0].product, "corporate");
    assert.ok(indexed.some((p) => p.document_id === "file_resume_doc"), "it reaches the Brain");
    const meta = metaOf("file_resume_doc");
    assert.equal(meta.chunks_indexed, 1);
    assert.equal(meta.resume_count, 1, "the finished row records that it was resumed");
});

await check("a resumed document keeps its count while it is parsed, so a crash loop still ends", async () => {
    // The job rewrites the whole row when it starts parsing; the count must survive that rewrite.
    const call = parsedNamed("quasar9-terms.md")[0];
    assert.equal(call?.rowMeta?.status, "parsing");
    assert.equal(call?.rowMeta?.resume_count, 1);
});

await check("the factory plane is covered too", async () => {
    await until(() => metaOf("file_resume_fact")?.status === "done", "the factory document reaches done");
    const calls = parsedNamed("bracket-spec.txt");
    assert.equal(calls.length, 1);
    assert.equal(calls[0].product, "factory");
    assert.equal(calls[0].body, fixture("file_resume_fact").body);
});

await check("rows that cannot be run again are failed with the reason, and never sent anywhere", async () => {
    const noblob = metaOf("file_resume_noblob");
    assert.equal(noblob.status, "failed");
    assert.match(noblob.reason, /restart.*upload it again/);
    const gone = metaOf("file_resume_gone");
    assert.equal(gone.status, "failed");
    assert.match(gone.reason, /restart.*upload it again/);
    const spent = metaOf("file_resume_spent");
    assert.equal(spent.status, "failed");
    assert.match(spent.reason, /restart/);
    for (const name of ["never-stored.md", "gone.md", "poison.md"]) {
        assert.equal(parsedNamed(name).length, 0, `${name} must not be parsed`);
    }
});

await check("a row the new process created, and a finished row, are left alone", async () => {
    assert.equal(metaOf("file_resume_new").status, "processing");
    assert.equal(metaOf("file_resume_new").resume_count, undefined);
    assert.equal(parsedNamed("fresh.md").length, 0, "its job belongs to the running process");
    assert.deepEqual(metaOf("file_resume_done"), { status: "done", blob_ext: ".md", chunks_indexed: 3 });
    assert.equal(parsedNamed("finished.md").length, 0);
});

await check("recordings wait for the transcriber to answer, then go to it one at a time", async () => {
    assert.equal(transcribed.length, 2, "both recordings were transcribed");
    assert.ok(asrReadyAt > 0, "the transcriber's health was polled until it answered");
    for (const t of transcribed) assert.ok(t.at >= asrReadyAt, `${t.filename} was sent before the transcriber was up`);
    assert.equal(maxInFlight, 1, "the transcriber takes one recording at a time");
});

await check("a recording is counted before it is sent, so a crash loop still ends", async () => {
    // A transcription writes nothing until it finishes; one that takes the process down must still be counted.
    for (const name of ["standup.wav", "voice-memo.mp3"]) {
        const t = transcribed.find((x) => x.filename === name);
        assert.equal(t?.rowMeta?.resume_count, 1, `${name} was sent uncounted`);
        assert.equal(t?.rowMeta?.status, "transcribing");
    }
});

await check("a busy transcriber is waited out, not taken as a failure", async () => {
    // After a Core-only restart the transcriber is still finishing the request the dead process sent.
    assert.deepEqual([...busyAnswers].sort(), ["standup.wav", "voice-memo.mp3"], "the fake refused each first attempt");
    for (const [name, id] of [["standup.wav", "recording_resume_mtg"], ["voice-memo.mp3", "file_resume_audio"]]) {
        assert.equal(transcribed.filter((x) => x.filename === name).length, 1, `${name}: the retry was accepted`);
        assert.equal(metaOf(id)?.status, "done", `${name} finished`);
    }
});

// The day a document is named after, as the BE writes it: in the user's zone (lib/relativeDates.ts userTimeZone).
const { userTimeZone } = await import("../src/lib/relativeDates.ts");
const jaDay = (d) => new Intl.DateTimeFormat("ja-JP", { timeZone: userTimeZone(), year: "numeric", month: "long", day: "numeric" }).format(d);

await check("a meeting recording is transcribed again, in the language it was uploaded with", async () => {
    const t = transcribed.find((x) => x.filename === "standup.wav");
    assert.ok(t, "standup.wav reached the transcriber");
    assert.equal(t.language, "ja");
    assert.equal(t.body, fixture("recording_resume_mtg").body, "from the stored original");
    const rec = metaOf("recording_resume_mtg");
    assert.equal(rec.status, "done");
    assert.equal(rec.meeting_id, "mtg-resume-1");
    // Found by its meeting, not its name: since 2026-11-27 a transcript is named after its meeting as a document in Files.
    const transcript = store("corporate")
        .listFiles()
        .find((f) => f.kind === "transcript" && JSON.parse(f.meta || "{}").meeting_id === "mtg-resume-1");
    assert.ok(transcript, "the meeting has its transcript");
    // A Japanese meeting: its document is named in Japanese.
    assert.equal(transcript.name, `standup — 文字起こし（${jaDay(new Date())}）.md`, "and its document in Files");
});

await check("an audio file uploaded to Files is transcribed again and finishes", async () => {
    const t = transcribed.find((x) => x.filename === "voice-memo.mp3");
    assert.ok(t, "voice-memo.mp3 reached the transcriber");
    assert.equal(t.body, fixture("file_resume_audio").body);
    const meta = metaOf("file_resume_audio");
    assert.equal(meta.status, "done");
    assert.equal(meta.segments?.[0]?.text, "transcript of voice-memo.mp3");
});

await check("a later restart runs only what is still unfinished", async () => {
    // The row the first pass left to "its" job is unfinished now (that process is gone); nothing else is.
    const again = await resumeInterruptedJobs({ startedAt: new Date().toISOString(), ...READY });
    assert.deepEqual(again, { found: 1, resumed: 1, failed: 0, left: 0 });
    await until(() => metaOf("file_resume_new")?.status === "done", "the remaining document reaches done");
    assert.equal(parsedNamed("fresh.md").length, 1);
    assert.equal(parsedNamed("quasar9-terms.md").length, 1, "a finished document is not parsed again");
    assert.equal(transcribed.length, 2, "a finished recording is not transcribed again");
});

await check("a meeting upload records the language it asked for, so a resume can use it", async () => {
    const app = buildApp();
    const server = app.listen(0, "127.0.0.1");
    await new Promise((r) => server.on("listening", r));
    try {
        const token = jwt.sign({ sub: TENANT, scope: "shinrai:ops:corporate" }, JWT_SECRET, {
            algorithm: "HS256",
            expiresIn: "1h",
        });
        const res = await fetch(
            `http://127.0.0.1:${server.address().port}/agent/meetings/mtg-lang/audio?filename=call.wav&lang=ja`,
            {
                method: "POST",
                headers: { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate", "content-type": "audio/wav" },
                body: Buffer.from("FAKE-WAV-CALL"),
            },
        );
        assert.equal(res.status, 202, await res.clone().text());
        const { recording } = await res.json();
        assert.equal(JSON.parse(recording.meta).asr_language, "ja");
        // let its live transcription finish before the store closes
        await until(() => JSON.parse(store("corporate").getFile(recording.file_id)?.meta || "{}").status === "done", "the upload transcribes");
    } finally {
        server.close();
    }
});

docFake.close();
asrFake.close();
// Close the singletons before removing their directory: Windows refuses to delete an open SQLite file (EBUSY).
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ninterrupted-jobs.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ninterrupted-jobs.smoke: ALL GREEN");
process.exit(0);
