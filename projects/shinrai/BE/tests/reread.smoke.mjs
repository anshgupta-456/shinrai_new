/**
 * reread.smoke.mjs — "Read again": a document whose extraction came back poor is re-read from its stored original.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Files view says which pages of a document could not be read ("Pages 11, 12 could not be read"); nothing let the user act
 * on it short of uploading the file again (a duplicate row). POST /agent/files/:id/reread runs the SAME job an upload does, from
 * the original the store kept, in the same row. Real routes, store and job; fake parser and Brain.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-reread-"));
process.env.SHINRAI_DB_PATH = join(dir, "rr.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const JWT_SECRET = "q".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
for (const k of ["SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_INGEST_IDENTITY_LLM", "SHINRAI_FASTLANE_URL", "SHINRAI_UNLIMITED_OCR_URL", "SIL_PRODUCT_OCR_URL", "SHINRAI_QWEN9B_DOC_URL"]) {
    delete process.env[k];
}

// ── fake parser + Brain: the first reading is poor, the second is whole ───────────────────────────────────────────────
const parser = { reads: 0, mode: "poor", slowMs: 0 };
const fake = createServer(async (req, res) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (req.method === "POST" && req.url === "/ingest") {
        parser.reads += 1;
        if (parser.slowMs) await new Promise((r) => setTimeout(r, parser.slowMs));
        if (parser.mode === "too_big") return send({ error: { en: "file exceeds the 20MB upload cap", ja: "ファイルが上限 20MB を超えています" } }, 413);
        const poor = parser.mode === "poor";
        const content = poor ? "Placement Brochure. Academic Cohort Overview" : "Placement Brochure. Academic Cohort Overview. 283 Total Candidates. 133 Students in ECE.";
        return send({
            source_kind: "ocr",
            page_count: 2,
            ocr_used: true,
            regions: [],
            quality: poor
                ? { ocr_used: true, empty_pages: [2], warnings: ["ocr_used", "sparse_pages"] }
                : { ocr_used: true, empty_pages: [], warnings: ["ocr_used"], rescued_pages: [2] },
            chunks: [{ index: 0, content, char_start: 0, char_end: content.length, page_start: 1, page_end: 2 }],
        });
    }
    if (req.method === "POST" && req.url === "/index") return send({ ok: true, chunks_indexed: 1 });
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${fake.address().port}`;
process.env.SHINRAI_INGEST_URL = base;
process.env.SHINRAI_BRAIN_URL = base;

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");

const TENANT = "tenant-reread";
const OTHER = "tenant-someone-else";
const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${app.address().port}`;
const tokenFor = (tenant, scope = "shinrai:ops:corporate") => jwt.sign({ sub: tenant, scope }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const headersFor = (tenant, product = "corporate", scope) => ({ Authorization: `Bearer ${tokenFor(tenant, scope)}`, "x-shinrai-product": product });
const auth = headersFor(TENANT);
const ns = () => getDb().open(TENANT, "corporate");
const meta = (id) => JSON.parse(ns().getFile(id)?.meta || "{}");
const settle = async (pred, what) => {
    for (let i = 0; i < 400; i++) {
        if (pred()) return;
        await new Promise((r) => setTimeout(r, 25));
    }
    assert.fail(`timed out waiting for ${what}`);
};
const reread = (id, headers = auth) => fetch(`${BE}/agent/files/${encodeURIComponent(id)}/reread`, { method: "POST", headers });

async function upload(name) {
    const r = await fetch(`${BE}/agent/ingest?async=1&filename=${encodeURIComponent(name)}`, {
        method: "POST",
        headers: { ...auth, "content-type": "application/pdf" },
        body: Buffer.from(`%PDF-1.4 fake ${name}`),
    });
    assert.ok([201, 202].includes(r.status), `upload answered ${r.status}`);
    return (await r.json()).file.file_id;
}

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

console.log("reread.smoke");

let id;
await check("a poorly extracted document is read again from its stored original, in the same row", async () => {
    parser.mode = "poor";
    id = await upload("tpc_brochure.pdf");
    await settle(() => meta(id).status === "done", "the first reading");
    assert.deepEqual(meta(id).quality.empty_pages, [2]);
    assert.equal(parser.reads, 1);
    const rowsBefore = ns().listFiles().length;
    parser.mode = "whole";
    const r = await reread(id);
    assert.equal(r.status, 202);
    assert.equal((await r.json()).file_id, id);
    await settle(() => meta(id).status === "done" && meta(id).quality?.empty_pages?.length === 0, "the second reading");
    assert.equal(parser.reads, 2, "the parser read it once more");
    assert.match(meta(id).extracted_text, /283 Total Candidates/, "the new text replaced the old");
    assert.deepEqual(meta(id).quality.rescued_pages, [2]);
    assert.equal(ns().listFiles().length, rowsBefore, "no duplicate row");
});

await check("a document being read is not started a second time", async () => {
    parser.mode = "whole";
    parser.slowMs = 400;
    const first = await reread(id);
    assert.equal(first.status, 202);
    const second = await reread(id);
    assert.equal(second.status, 409);
    assert.equal((await second.json()).error, "already_processing");
    await settle(() => meta(id).status === "done", "the read finishes");
    parser.slowMs = 0;
    assert.equal(parser.reads, 3, "one read, not two");
});

await check("a file that is not in this tenant's store is a 404 — another tenant cannot read it again", async () => {
    assert.equal((await reread("nope")).status, 404);
    assert.equal((await reread(id, headersFor(OTHER))).status, 404);
    const before = parser.reads;
    await new Promise((r) => setTimeout(r, 100));
    assert.equal(parser.reads, before);
});

await check("a file in the other product's store is a 404 too", async () => {
    assert.equal((await reread(id, headersFor(TENANT, "education", "shinrai:ops:education"))).status, 404);
});

await check("a stored original that is gone is a clear 409, and the document is left as it was", async () => {
    const gone = await upload("gone.pdf");
    await settle(() => meta(gone).status === "done", "uploaded");
    const { deleteBlob } = await import("../src/lib/blobStore.ts");
    deleteBlob(TENANT, "corporate", gone, meta(gone).blob_ext);
    const before = parser.reads;
    const r = await reread(gone);
    assert.equal(r.status, 409);
    assert.equal((await r.json()).error, "original_missing");
    assert.equal(meta(gone).status, "done", "nothing was claimed");
    assert.equal(parser.reads, before);
});

await check("something that is not a document (a recording) is refused", async () => {
    ns().insertFile({
        file_id: "rec-1", tenant_id: TENANT, product: "corporate", name: "call.wav", kind: "recording", folder: "/", size_bytes: 3,
        created_at: new Date().toISOString(), meta: JSON.stringify({ status: "done", blob_ext: ".wav" }),
    });
    const r = await reread("rec-1");
    assert.equal(r.status, 409);
    assert.equal((await r.json()).error, "not_a_document");
});

// ── how large a document may be: one setting, read when used (lib/uploadLimit.ts) ───────────────────────────────────────
// A 22 MB, 78-page lecture deck passed the BE's old 25 MB limit and was refused by the sidecar's 20 MB one — "ingest 413",
// nothing read. Now the BE takes up to the setting (default 100 MB) and a refused document can be read again.
const bigPdf = (mb) => Buffer.concat([Buffer.from("%PDF-1.4 big\n"), Buffer.alloc(mb * 1024 * 1024, 0x20)]);
const uploadBytes = (name, body) =>
    fetch(`${BE}/agent/ingest?async=1&filename=${encodeURIComponent(name)}`, {
        method: "POST",
        headers: { ...auth, "content-type": "application/pdf" },
        body,
    });

await check("a 30 MB document is accepted and reaches the parser (the old cap refused anything over 25 MB)", async () => {
    parser.mode = "whole";
    const before = parser.reads;
    const r = await uploadBytes("lecture-deck.pdf", bigPdf(30));
    assert.ok([201, 202].includes(r.status), `answered ${r.status}`);
    const big = (await r.json()).file.file_id;
    await settle(() => meta(big).status === "done", "the big document is read");
    assert.equal(parser.reads, before + 1, "the parser got it");
});

await check("a document over the configured cap is refused before it reaches the parser", async () => {
    process.env.SHINRAI_INGEST_MAX_UPLOAD_MB = "1";
    try {
        const before = parser.reads;
        const r = await uploadBytes("too-big.pdf", bigPdf(2));
        assert.equal(r.status, 413, "an oversized upload is the request's fault (it was a bare 500 internal_error)");
        const body = await r.json();
        assert.equal(body.error, "payload_too_large");
        assert.equal(body.limit_bytes, 1024 * 1024);
        assert.match(body.message, /1 ?MB/);
        await new Promise((res) => setTimeout(res, 100));
        assert.equal(parser.reads, before, "the parser never saw it");
    } finally {
        delete process.env.SHINRAI_INGEST_MAX_UPLOAD_MB;
    }
});

await check("a document the parser refused for size is read when Read again is used after the cap is raised", async () => {
    parser.mode = "too_big";
    const r = await uploadBytes("unit-1.pdf", bigPdf(1));
    const refused = (await r.json()).file.file_id;
    await settle(() => meta(refused).status === "failed", "the refusal is recorded");
    assert.match(String(meta(refused).reason), /413/);
    assert.ok(meta(refused).blob_ext, "the original is kept");
    parser.mode = "whole";
    const again = await reread(refused);
    assert.equal(again.status, 202);
    await settle(() => meta(refused).status === "done", "the second reading");
    assert.match(meta(refused).extracted_text, /283 Total Candidates/);
});

await check("the file list says whether the vision lane is on, so the Files view knows a weak-page re-read can help", async () => {
    const list = async () => (await (await fetch(`${BE}/agent/files`, { headers: auth })).json());
    const saved = process.env.SHINRAI_WEAK_PAGE_VISION_URL;
    try {
        delete process.env.SHINRAI_WEAK_PAGE_VISION_URL;
        const off = await list();
        assert.equal(off.weak_page_vision, false, "off by default");
        assert.ok(Array.isArray(off.files), "the files are still there");
        process.env.SHINRAI_WEAK_PAGE_VISION_URL = "http://127.0.0.1:1/v1";
        assert.equal((await list()).weak_page_vision, true, "on when the lane is configured");
    } finally {
        if (saved === undefined) delete process.env.SHINRAI_WEAK_PAGE_VISION_URL;
        else process.env.SHINRAI_WEAK_PAGE_VISION_URL = saved;
    }
});

await check("no login, no re-read", async () => {
    const r = await fetch(`${BE}/agent/files/${id}/reread`, { method: "POST", headers: { "x-shinrai-product": "corporate" } });
    assert.equal(r.status, 401);
});

app.close();
fake.close();
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nreread.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nreread.smoke: ALL GREEN");
process.exit(0);
