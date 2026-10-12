/**
 * document-retry.smoke.mjs — a document that met a down service is finished later, by itself.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Email attachments and Files uploads go through the ingest sidecar (and, for scans, OCR on the GPU box) and then
 * into the Brain, whose embedder is also on the box. When the box or a sidecar was down, the document failed for
 * good ("ingest 503") — or, worse, parsed fine, failed to index, and was still marked `done` with nothing in the
 * Brain. Now a failure caused by an unavailable service is `failed` + `retryable` with a `retry_at`, and the retry
 * sweep re-runs the job from the stored original when that time comes, backing off and giving up after a limit.
 * A file the parser genuinely cannot read is still failed for good. Real jobs, fake sidecar and Brain.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-doc-retry-"));
process.env.SHINRAI_DB_PATH = join(dir, "retry.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const k of [
    "SHINRAI_FACTORY_BRAIN_URL",
    "SHINRAI_INGEST_CONTEXTUAL_PREFIX",
    "SHINRAI_INGEST_IDENTITY_LLM",
    "SHINRAI_FASTLANE_URL",
    "SHINRAI_UNLIMITED_OCR_URL",
    "SIL_PRODUCT_OCR_URL",
    "SHINRAI_QWEN9B_DOC_URL",
]) {
    delete process.env[k];
}

let sidecarMode = "ok"; // ok | down | unreadable | ocr_down
let brainDown = false;
const parsedNames = [];
const fake = createServer(async (req, res) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (req.method === "GET" && req.url === "/health") return send({ status: "healthy" });
    if (req.method === "POST" && req.url === "/ingest") {
        const text = Buffer.concat(chunks).toString("utf8");
        parsedNames.push(/filename="([^"]+)"/.exec(text)?.[1] ?? "");
        if (sidecarMode === "down") return send({ error: { en: "OCR server unavailable" } }, 503);
        if (sidecarMode === "unreadable") return send({ error: { en: "OCR could not process this document's pages" } }, 422);
        const body = text.slice(text.indexOf("\r\n\r\n", text.indexOf('name="file"')) + 4).split("\r\n--")[0];
        // The parser ANSWERED, but its OCR server was unreachable: the text layer was read, the image pages were not.
        const quality =
            sidecarMode === "ocr_down"
                ? { ocr_used: false, empty_pages: [2], warnings: ["sparse_pages", "ocr_unavailable"], ocr_unavailable: true }
                : undefined;
        return send({ source_kind: "text", page_count: 1, ocr_used: false, regions: [], ...(quality ? { quality } : {}), chunks: [{ index: 0, content: body, char_start: 0, char_end: body.length, page_start: 1, page_end: 1 }] });
    }
    if (req.method === "POST" && req.url === "/index") {
        if (brainDown) return send({ error: { en: "embedding backend unavailable — document not indexed" } }, 503);
        return send({ ok: true, chunks_indexed: 1 });
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${fake.address().port}`;
process.env.SHINRAI_INGEST_URL = base;
process.env.SHINRAI_BRAIN_URL = base;

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { ingestDocumentBytes } = await import("../src/routes/ingest.ts");
const { retryFailedJobs, MAX_RETRIES } = await import("../src/lib/interruptedJobs.ts");

const TENANT = "tenant-retry";
const ns = () => getDb().open(TENANT, "corporate");
const metaOf = (id) => JSON.parse(ns().getFile(id)?.meta || "{}");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(cond, what, ms = 10_000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await sleep(30);
    }
    assert.fail(`timed out waiting for: ${what}`);
}
const settled = (id) => ["done", "failed"].includes(metaOf(id).status);
const upload = (id, name) => ingestDocumentBytes({ tenant: TENANT, product: "corporate", fileId: id, filename: name, bytes: Buffer.from(`${name} body text, long enough to keep.`) });
const later = (id) => Date.parse(metaOf(id).retry_at) + 1000; // a "now" just past this row's retry time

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

console.log("document-retry.smoke");

await check("a document whose parser is unavailable is failed as retryable, and finished once the parser is back", async () => {
    sidecarMode = "down";
    upload("doc-parser", "parser-down.md");
    await until(() => settled("doc-parser"), "the first attempt settles");
    const m = metaOf("doc-parser");
    assert.equal(m.status, "failed");
    assert.equal(m.retryable, true);
    assert.match(m.reason, /parser was unavailable.*retrying automatically/);
    assert.ok(Date.parse(m.retry_at) > Date.now(), "the retry is scheduled, not immediate");
    assert.deepEqual(await retryFailedJobs({ now: Date.now() }), { retried: 0, gave_up: 0 }, "nothing runs before its time");
    sidecarMode = "ok";
    assert.deepEqual(await retryFailedJobs({ now: later("doc-parser") }), { retried: 1, gave_up: 0 });
    await until(() => metaOf("doc-parser").status === "done", "the retry finishes the document");
    assert.equal(metaOf("doc-parser").chunks_indexed, 1);
    assert.equal(metaOf("doc-parser").retry_count, 1);
});

await check("a document parsed while the Brain is down is not reported done: it is retried and indexed", async () => {
    brainDown = true;
    upload("doc-brain", "brain-down.md");
    await until(() => settled("doc-brain"), "the first attempt settles");
    const m = metaOf("doc-brain");
    assert.equal(m.status, "failed", "parsed but not in the Brain is not done");
    assert.equal(m.retryable, true);
    assert.match(m.reason, /Brain was unavailable.*retrying automatically/);
    brainDown = false;
    assert.deepEqual(await retryFailedJobs({ now: later("doc-brain") }), { retried: 1, gave_up: 0 });
    await until(() => metaOf("doc-brain").status === "done", "the retry indexes it");
    assert.equal(metaOf("doc-brain").chunks_indexed, 1);
});

await check("an unreachable parser (nothing listening) is retryable too", async () => {
    process.env.SHINRAI_INGEST_URL = "http://127.0.0.1:1";
    upload("doc-refused", "refused.md");
    await until(() => settled("doc-refused"), "the first attempt settles");
    process.env.SHINRAI_INGEST_URL = base;
    assert.equal(metaOf("doc-refused").retryable, true);
    assert.match(metaOf("doc-refused").reason, /could not be reached.*retrying automatically/);
    assert.deepEqual(await retryFailedJobs({ now: later("doc-refused") }), { retried: 1, gave_up: 0 });
    await until(() => metaOf("doc-refused").status === "done", "the retry finishes it");
});

await check("a file the parser cannot read is failed for good, with the parser's own reason, and never retried", async () => {
    sidecarMode = "unreadable";
    upload("doc-bad", "unreadable.pdf");
    await until(() => settled("doc-bad"), "it settles");
    sidecarMode = "ok";
    const m = metaOf("doc-bad");
    assert.equal(m.status, "failed");
    assert.notEqual(m.retryable, true);
    assert.match(m.reason, /ingest 422: OCR could not process/);
    const calls = parsedNames.filter((n) => n === "unreadable.pdf").length;
    assert.deepEqual(await retryFailedJobs({ now: Date.now() + 365 * 86400e3 }), { retried: 0, gave_up: 0 });
    assert.equal(parsedNames.filter((n) => n === "unreadable.pdf").length, calls);
});

await check(`retries back off, and stop after ${MAX_RETRIES} attempts with a reason that says so`, async () => {
    sidecarMode = "down";
    upload("doc-never", "never-back.md");
    await until(() => settled("doc-never"), "the first attempt settles");
    const gaps = [];
    for (let i = 1; i <= MAX_RETRIES; i++) {
        const m = metaOf("doc-never");
        gaps.push(Date.parse(m.retry_at) - Date.parse(m.failed_at));
        assert.deepEqual(await retryFailedJobs({ now: later("doc-never") }), { retried: 1, gave_up: 0 }, `attempt ${i}`);
        await until(() => metaOf("doc-never").retry_count === i && settled("doc-never"), `attempt ${i} settles`);
    }
    assert.ok(gaps[1] > gaps[0] && gaps[3] > gaps[2], "each wait is longer than the one before");
    assert.ok(gaps.at(-1) <= 6 * 3600e3 + 1000, "capped at six hours");
    assert.deepEqual(await retryFailedJobs({ now: later("doc-never") }), { retried: 0, gave_up: 1 });
    const m = metaOf("doc-never");
    assert.equal(m.status, "failed");
    assert.notEqual(m.retryable, true);
    assert.match(m.reason, new RegExp(`gave up after ${MAX_RETRIES} attempts`));
    sidecarMode = "ok";
});

await check("a document read while OCR was down is usable now, and is read again by itself when OCR is back", async () => {
    sidecarMode = "ocr_down";
    upload("doc-ocr", "brochure.md");
    await until(() => settled("doc-ocr"), "the first attempt settles");
    const m = metaOf("doc-ocr");
    assert.equal(m.status, "done", "what the text layer held is indexed and searchable now");
    assert.equal(m.chunks_indexed, 1);
    assert.equal(m.ocr_pending, true, "but it is flagged: its image pages were never read");
    assert.equal(m.quality.ocr_unavailable, true);
    assert.ok(Date.parse(m.retry_at) > Date.now(), "the second reading is scheduled, not immediate");
    assert.match(m.reason, /OCR was unavailable/);
    assert.deepEqual(await retryFailedJobs({ now: Date.now() }), { retried: 0, gave_up: 0 }, "nothing runs before its time");
    sidecarMode = "ok";
    assert.deepEqual(await retryFailedJobs({ now: later("doc-ocr") }), { retried: 1, gave_up: 0 });
    await until(() => metaOf("doc-ocr").status === "done" && !metaOf("doc-ocr").ocr_pending, "the second reading finishes it");
    const after = metaOf("doc-ocr");
    assert.equal(after.retry_count, 1);
    assert.notEqual(after.quality?.ocr_unavailable, true, "the card no longer says OCR was down");
    assert.equal(after.retry_at, undefined);
    assert.deepEqual(await retryFailedJobs({ now: Date.now() + 365 * 86400e3 }), { retried: 0, gave_up: 0 }, "and it is not read a third time");
});

await check("OCR still down at the second reading: pending again, later, and counted", async () => {
    sidecarMode = "ocr_down";
    upload("doc-ocr2", "still-down.md");
    await until(() => settled("doc-ocr2"), "the first attempt settles");
    const first = Date.parse(metaOf("doc-ocr2").retry_at) - Date.now();
    assert.deepEqual(await retryFailedJobs({ now: later("doc-ocr2") }), { retried: 1, gave_up: 0 });
    await until(() => metaOf("doc-ocr2").retry_count === 1 && settled("doc-ocr2"), "the second reading settles");
    const m = metaOf("doc-ocr2");
    assert.equal(m.status, "done");
    assert.equal(m.ocr_pending, true);
    assert.ok(Date.parse(m.retry_at) - Date.now() > first, "the wait doubled");
    // Leave nothing pending for the next case: OCR comes back, and the document is read properly.
    sidecarMode = "ok";
    assert.deepEqual(await retryFailedJobs({ now: later("doc-ocr2") }), { retried: 1, gave_up: 0 });
    await until(() => metaOf("doc-ocr2").status === "done" && !metaOf("doc-ocr2").ocr_pending, "OCR is back and it is read");
});

await check(`a document whose OCR never comes back is given up on after ${MAX_RETRIES} readings, but stays usable`, async () => {
    sidecarMode = "ocr_down";
    upload("doc-ocr3", "never-ocr.md");
    await until(() => settled("doc-ocr3"), "the first attempt settles");
    for (let i = 1; i <= MAX_RETRIES; i++) {
        assert.deepEqual(await retryFailedJobs({ now: later("doc-ocr3") }), { retried: 1, gave_up: 0 }, `reading ${i}`);
        await until(() => metaOf("doc-ocr3").retry_count === i && metaOf("doc-ocr3").status === "done", `reading ${i} settles`);
    }
    assert.equal(metaOf("doc-ocr3").ocr_pending, undefined, "the last reading does not schedule another");
    assert.match(metaOf("doc-ocr3").reason, /OCR never became available/i);
    assert.deepEqual(await retryFailedJobs({ now: Date.now() + 365 * 86400e3 }), { retried: 0, gave_up: 0 });
    assert.equal(metaOf("doc-ocr3").status, "done", "what was read stays searchable");
    sidecarMode = "ok";
});

await check("a document read with OCR available is never flagged", async () => {
    sidecarMode = "ok";
    upload("doc-fine", "fine.md");
    await until(() => settled("doc-fine"), "it settles");
    assert.equal(metaOf("doc-fine").ocr_pending, undefined);
    assert.deepEqual(await retryFailedJobs({ now: Date.now() + 365 * 86400e3 }), { retried: 0, gave_up: 0 });
});

fake.close();
// Close both planes before removing their directory: the retry sweep looks at the Factory plane too, and Windows
// refuses to delete an open SQLite file (EBUSY).
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ndocument-retry.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ndocument-retry.smoke: ALL GREEN");
process.exit(0);
