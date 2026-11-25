/**
 * long-document-index.smoke.mjs — a long document reaches the Brain whole, or its row says how much of it did.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found 2026-11-08: every document was cut to its first 400 chunks before indexing, silently ("Data Mining: The Textbook",
 * 746 pages, was marked done with exactly 400). Real ingest job, fake parser (answers with as many chunks as the file name
 * asks for) and fake Brain (records how many it was sent, and refuses more than its own limit like GBrain does).
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-long-index-"));
process.env.SHINRAI_DB_PATH = join(dir, "long.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const k of [
    "SHINRAI_FACTORY_BRAIN_URL",
    "SHINRAI_INGEST_CONTEXTUAL_PREFIX",
    "SHINRAI_INGEST_IDENTITY_LLM",
    "SHINRAI_FASTLANE_URL",
    "SHINRAI_UNLIMITED_OCR_URL",
    "SIL_PRODUCT_OCR_URL",
    "SHINRAI_QWEN9B_DOC_URL",
    "SHINRAI_WEAK_PAGE_VISION_URL",
]) {
    delete process.env[k];
}

const BRAIN_LIMIT = 5000; // brain/shinrai_gbrain/guards.py MAX_CHUNKS_PER_DOC
const sent = {};
const fake = createServer(async (req, res) => {
    const parts = [];
    for await (const c of req) parts.push(c);
    const raw = Buffer.concat(parts).toString("utf8");
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (req.method === "GET" && req.url === "/health") return send({ status: "healthy" });
    if (req.method === "POST" && req.url === "/ingest") {
        const name = /filename="([^"]+)"/.exec(raw)?.[1] ?? "";
        const n = Number(/chunks-(\d+)/.exec(name)?.[1] ?? 1);
        const chunks = Array.from({ length: n }, (_, i) => {
            const content = `Part ${i} of the long document, with enough words to be a chunk of its own.`;
            return { index: i, content, char_start: i * 100, char_end: i * 100 + content.length, page_start: 1 + Math.floor(i / 4), page_end: 1 + Math.floor(i / 4) };
        });
        return send({ source_kind: "born_digital", page_count: Math.ceil(n / 4), ocr_used: false, regions: [], chunks });
    }
    if (req.method === "POST" && req.url === "/index") {
        const body = JSON.parse(raw);
        sent[body.document_id] = body.chunks.length;
        if (body.chunks.length > BRAIN_LIMIT) return send({ error: { en: "chunks must be a list (bounded)" } }, 422);
        return send({ ok: true, chunks_indexed: body.chunks.length });
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${fake.address().port}`;
process.env.SHINRAI_INGEST_URL = base;
process.env.SHINRAI_BRAIN_URL = base;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { ingestDocumentBytes } = await import("../src/routes/ingest.ts");

const TENANT = "tenant-long";
const metaOf = (id) => JSON.parse(getDb().open(TENANT, "corporate").getFile(id)?.meta || "{}");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(cond, what, ms = 20_000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await sleep(30);
    }
    assert.fail(`timed out waiting for: ${what}`);
}
const settled = (id) => ["done", "failed"].includes(metaOf(id).status);
const upload = (id, name) => ingestDocumentBytes({ tenant: TENANT, product: "corporate", fileId: id, filename: name, bytes: Buffer.from(`${name} body`) });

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

console.log("long-document-index.smoke");

await check("a document of 450 chunks reaches the Brain whole (it used to stop at 400)", async () => {
    upload("doc-450", "chunks-450.md");
    await until(() => settled("doc-450"), "the job settles");
    const m = metaOf("doc-450");
    assert.equal(m.status, "done");
    assert.equal(sent["doc-450"], 450);
    assert.equal(m.chunks_indexed, 450);
    assert.equal(m.index_partial, undefined, "nothing was left out");
});

await check("a document longer than the Brain takes is indexed up to the limit and says what is not searchable", async () => {
    upload("doc-huge", `chunks-${BRAIN_LIMIT + 200}.md`);
    await until(() => settled("doc-huge"), "the job settles");
    const m = metaOf("doc-huge");
    assert.equal(m.status, "done", "the Brain took the part it accepts: not refused, not retried forever");
    assert.equal(sent["doc-huge"], BRAIN_LIMIT);
    assert.equal(m.chunks_indexed, BRAIN_LIMIT);
    assert.deepEqual(m.index_partial, { indexed: BRAIN_LIMIT, total: BRAIN_LIMIT + 200 });
    assert.match(m.reason ?? "", /5,000 of 5,200/);
});

fake.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* Windows may still hold the db */
}
if (failures) {
    console.error(`long-document-index.smoke: ${failures} failing`);
    process.exit(1);
}
console.log("long-document-index.smoke: all passed");
process.exit(0);
