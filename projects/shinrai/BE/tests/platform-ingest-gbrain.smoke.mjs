/**
 * platform-ingest-gbrain.smoke.mjs — hermetic Core platform ingest → GBrain /index.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Proves the non-local-first path (Core does NOT embed):
 *   POST /agent/ingest → fake ingest sidecar → Core → fake GBrain /index
 * with principal-bound tenant/product (never from upload body), local-first OFF.
 * Live Core→sidecar→GBrain→Spark needs H200 + tunnel (see ops/h200-*).
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { getDb } from "../src/db/shinraiDb.ts";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-plat-ingest-"));
const JWT_SECRET = "plat-ingest-smoke-secret-padded-32c!";

process.env.SHINRAI_DB_PATH = join(dir, "plat.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_MOAT_SECRET = "c".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
delete process.env.SHINRAI_LOCAL_FIRST;
delete process.env.SHINRAI_DATA_ROOT;
delete process.env.SHINRAI_UNLIMITED_OCR_URL;
delete process.env.SHINRAI_QWEN9B_DOC_URL;
delete process.env.SIL_PRODUCT_OCR_URL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
// Force hybrid lane to fail-soft onto sidecar chunks (no OCR/Qwen).
process.env.SHINRAI_DOC_LANE = "pixelrag";

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}\n    ${err?.stack ?? err}`);
    }
}

const sidecarHits = [];
let sidecarMode = "ok"; // ok | fail
const fakeSidecar = createServer((req, res) => {
    const url = req.url || "/";
    if (req.method === "POST" && (url === "/ingest" || url.startsWith("/ingest?"))) {
        let raw = Buffer.alloc(0);
        req.on("data", (c) => {
            raw = Buffer.concat([raw, c]);
        });
        req.on("end", () => {
            // Multipart: pull tenant_id / product from text parts (rough parse).
            const text = raw.toString("utf8");
            const tenantMatch = /name="tenant_id"\r?\n\r?\n([^\r\n]+)/.exec(text);
            const productMatch = /name="product"\r?\n\r?\n([^\r\n]+)/.exec(text);
            sidecarHits.push({
                tenant_id: tenantMatch?.[1] ?? null,
                product: productMatch?.[1] ?? null,
                bytes: raw.length,
            });
            if (sidecarMode === "fail") {
                res.writeHead(500, { "content-type": "application/json" });
                res.end(JSON.stringify({ error: "sidecar_boom" }));
                return;
            }
            res.writeHead(200, { "content-type": "application/json" });
            res.end(
                JSON.stringify({
                    source_kind: "text",
                    page_count: 1,
                    ocr_used: false,
                    chunks: [
                        {
                            text: "Payment deadline is the 25th of each month.",
                            content: "Payment deadline is the 25th of each month.",
                            char_start: 0,
                            char_end: 42,
                            page_start: 1,
                            page_end: 1,
                        },
                    ],
                    regions: [
                        {
                            page_number: 1,
                            bbox: [10, 20, 400, 80],
                            content: "Payment deadline is the 25th of each month.",
                        },
                    ],
                    tables: [],
                }),
            );
        });
        return;
    }
    // PixelRAG may probe /render or /chunk-markdown — refuse so hybrid fails soft.
    res.writeHead(404).end("nope");
});
await new Promise((r) => fakeSidecar.listen(0, "127.0.0.1", r));
process.env.SHINRAI_INGEST_URL = `http://127.0.0.1:${fakeSidecar.address().port}`;

const indexCalls = [];
let brainMode = "ok"; // ok | down (close server) | non200
const fakeBrain = createServer((req, res) => {
    if (req.method === "POST" && req.url === "/index") {
        let body = "";
        req.on("data", (c) => (body += c));
        req.on("end", () => {
            const parsed = JSON.parse(body);
            indexCalls.push(parsed);
            if (brainMode === "non200") {
                res.writeHead(503, { "content-type": "application/json" });
                res.end(JSON.stringify({ error: "busy" }));
                return;
            }
            res.writeHead(200, { "content-type": "application/json" });
            res.end(
                JSON.stringify({
                    ok: true,
                    chunks_indexed: Array.isArray(parsed.chunks) ? parsed.chunks.length : 0,
                }),
            );
        });
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${fakeBrain.address().port}`;

const { buildApp } = await import("../src/app.ts");
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;

// Mint PRODUCT-SCOPED OPS tokens only: `{ sub: <tenant>, scope: "shinrai:ops:<product>" }`.
// requireAuth (middleware/auth.ts) accepts exactly two shapes — a version-bound
// password token checked against a real user row + membership, or this one. The
// historical `{ sub, tid, prd }` shape is DENIED, and mintAuthToken refuses to
// issue it. With an ops token the ns tenant is the `sub`, so `sub` is the tenant.
function mint(claims) {
    return jwt.sign(claims, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
}

async function ingest(token, product, filename, bytes) {
    const q = new URLSearchParams({ filename, kind: "doc" });
    const res = await fetch(`${BE}/agent/ingest?${q}`, {
        method: "POST",
        headers: {
            Authorization: `Bearer ${token}`,
            "x-shinrai-product": product,
            "content-type": "application/octet-stream",
        },
        body: bytes,
    });
    const text = await res.text();
    let body;
    try {
        body = JSON.parse(text);
    } catch {
        body = { raw: text };
    }
    return { status: res.status, body };
}

const corpToken = mint({ sub: "tenant-corp", scope: "shinrai:ops:corporate" });
const eduToken = mint({ sub: "tenant-edu", scope: "shinrai:ops:education" });
const sample = Buffer.from("Payment deadline is the 25th of each month.\n", "utf8");

console.log("platform-ingest-gbrain.smoke");

await check("corporate ingest → sidecar + GBrain /index (principal ns)", async () => {
    sidecarHits.length = 0;
    indexCalls.length = 0;
    sidecarMode = "ok";
    brainMode = "ok";
    const { status, body } = await ingest(corpToken, "corporate", "terms.txt", sample);
    assert.equal(status, 201, JSON.stringify(body));
    assert.equal(body.chunks_indexed, 1);
    assert.ok(body.file?.file_id);
    assert.equal(sidecarHits.length, 1);
    assert.equal(sidecarHits[0].tenant_id, "tenant-corp");
    assert.equal(sidecarHits[0].product, "corporate");
    assert.equal(indexCalls.length, 1);
    assert.equal(indexCalls[0].tenant_id, "tenant-corp");
    assert.equal(indexCalls[0].product, "corporate");
    assert.equal(indexCalls[0].document_id, body.file.file_id);
    assert.equal(indexCalls[0].title, "terms.txt");
    assert.ok(Array.isArray(indexCalls[0].chunks) && indexCalls[0].chunks.length === 1);
    assert.match(indexCalls[0].chunks[0].content, /25th/);
    // TRUST: bbox from sidecar regions rides through
    assert.deepEqual(indexCalls[0].chunks[0].bbox, [10, 20, 400, 80]);
});

await check("education ingest wall: edu ns only (no corp bleed)", async () => {
    sidecarHits.length = 0;
    indexCalls.length = 0;
    const { status, body } = await ingest(eduToken, "education", "edu-note.txt", sample);
    assert.equal(status, 201, JSON.stringify(body));
    assert.equal(body.chunks_indexed, 1);
    assert.equal(sidecarHits[0].tenant_id, "tenant-edu");
    assert.equal(sidecarHits[0].product, "education");
    assert.equal(indexCalls[0].tenant_id, "tenant-edu");
    assert.equal(indexCalls[0].product, "education");
    assert.notEqual(indexCalls[0].tenant_id, "tenant-corp");
});

await check("GBrain non-200 → file kept, chunks_indexed 0 (honest skip)", async () => {
    indexCalls.length = 0;
    brainMode = "non200";
    const { status, body } = await ingest(corpToken, "corporate", "keep.txt", sample);
    brainMode = "ok";
    assert.equal(status, 201, JSON.stringify(body));
    assert.equal(body.chunks_indexed, 0);
    assert.ok(body.file?.file_id);
    assert.equal(indexCalls.length, 1);
});

await check("sidecar failure → 502 ingest_failed", async () => {
    sidecarMode = "fail";
    const before = indexCalls.length;
    const { status, body } = await ingest(corpToken, "corporate", "boom.txt", sample);
    sidecarMode = "ok";
    assert.equal(status, 502);
    assert.equal(body.error, "ingest_failed");
    assert.equal(indexCalls.length, before);
});

await check("grounding OFF (brain URL unset) → no /index, still 201", async () => {
    const prev = process.env.SHINRAI_BRAIN_URL;
    delete process.env.SHINRAI_BRAIN_URL;
    indexCalls.length = 0;
    // Re-import won't rebind env already read — brainBaseUrl reads env each call.
    const { status, body } = await ingest(corpToken, "corporate", "ungrounded.txt", sample);
    process.env.SHINRAI_BRAIN_URL = prev;
    assert.equal(status, 201, JSON.stringify(body));
    assert.equal(body.chunks_indexed, 0);
    assert.equal(indexCalls.length, 0);
});

server.close();
fakeSidecar.close();
fakeBrain.close();
getDb().close();
rmSync(dir, { recursive: true, force: true });

if (failures > 0) {
    console.error(`\nplatform-ingest-gbrain.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nplatform-ingest-gbrain.smoke: ALL GREEN");
