/**
 * local-first-ingest.smoke.mjs — hermetic Core local-first ingest/retrieve wedge.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Proves: SHINRAI_LOCAL_FIRST=1 + SHINRAI_DATA_ROOT → bytes only under data root,
 * dim=1024, no GBrain write, never Spark /v1/ocr, search hits local chunks.
 * Stub OCR/embed HTTP when URLs point at the fake server.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";

import {
    assertNotSparkOcr,
    isLocalFirst,
    localEmbed,
    localIngest,
    localSearch,
    SPARK_EMBED_DIM,
    workspaceIdFor,
} from "../src/lib/localFirst/index.ts";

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

const hits = { ocr: 0, embed: 0, sparkOcr: 0 };

const fake = http.createServer((req, res) => {
    const url = req.url || "/";
    if (url.includes("/v1/ocr") && !url.includes("parse")) {
        hits.sparkOcr += 1;
        res.writeHead(500, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: "spark_ocr_forbidden" }));
        return;
    }
    let raw = Buffer.alloc(0);
    req.on("data", (c) => {
        raw = Buffer.concat([raw, c]);
    });
    req.on("end", () => {
        if (req.method === "POST" && (url.startsWith("/v1/parse") || url === "/v1/parse")) {
            hits.ocr += 1;
            res.writeHead(200, { "Content-Type": "application/json" });
            res.end(
                JSON.stringify({
                    markdown:
                        "# Payment terms\n\nThe rent payment deadline is the 25th of each month.\n\n## Notes\n\nWire transfer only.",
                    regions: [],
                }),
            );
            return;
        }
        if (req.method === "POST" && url === "/v1/embed") {
            hits.embed += 1;
            const body = raw.length ? JSON.parse(raw.toString("utf8")) : {};
            assert.equal(typeof body.input, "string");
            assert.equal(body.model, "embed");
            // Return a real 1024-d vector
            const emb = Array.from({ length: SPARK_EMBED_DIM }, (_, i) => ((i % 17) - 8) / 8);
            res.writeHead(200, { "Content-Type": "application/json" });
            res.end(JSON.stringify({ embeddings: [emb], dimensions: SPARK_EMBED_DIM }));
            return;
        }
        res.writeHead(404);
        res.end("nope");
    });
});

await new Promise((resolve) => fake.listen(0, "127.0.0.1", resolve));
const { port } = fake.address();
const base = `http://127.0.0.1:${port}`;

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-"));
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
    OCR: process.env.SIL_PRODUCT_OCR_URL,
    UNL: process.env.SHINRAI_UNLIMITED_OCR_URL,
    SPARK: process.env.SHINRAI_SPARK_URL,
};

process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;
process.env.SIL_PRODUCT_OCR_URL = `${base}/v1/parse`;
process.env.SHINRAI_SPARK_URL = base;
delete process.env.SHINRAI_UNLIMITED_OCR_URL;

console.log("local-first-ingest.smoke");

await check("flag on requires data root semantics", () => {
    assert.equal(isLocalFirst(), true);
    assert.ok(tmpRoot.length > 0);
});

await check("P5-C4 refuses Spark /v1/ocr", () => {
    assert.throws(() => assertNotSparkOcr(`${base}/v1/ocr`), /must not be Spark/);
});

const tenant = "t-lf-smoke";
const product = "corporate";
const docBytes = Buffer.from("ignored-by-live-ocr-stub-body", "utf8");

let ingestOut;
await check("local ingest stores under data root (dim=1024, no gbrain)", async () => {
    ingestOut = await localIngest({
        tenant,
        product,
        bytes: docBytes,
        filename: "slice-payment.txt",
        docId: "file_lfsmoke001",
        fetchImpl: globalThis.fetch,
    });
    assert.equal(ingestOut.local_first, true);
    assert.equal(ingestOut.gbrain_written, false);
    assert.equal(ingestOut.server_blob_written, false);
    assert.equal(ingestOut.vectors_dim, SPARK_EMBED_DIM);
    assert.equal(ingestOut.extract.not_spark_ocr, true);
    assert.ok(ingestOut.chunks_indexed >= 1);
    assert.equal(hits.sparkOcr, 0);
    assert.ok(hits.ocr >= 1, "OCR stub should be hit");
    assert.ok(hits.embed >= 1, "embed stub should be hit");

    const wsId = workspaceIdFor(tenant, product);
    assert.equal(ingestOut.workspace_id, wsId);
    const wsDir = path.join(tmpRoot, "workspaces", wsId);
    assert.ok(fs.existsSync(wsDir), "workspace dir exists");
    assert.ok(fs.existsSync(path.join(wsDir, "index.db")));
    assert.ok(fs.existsSync(path.join(wsDir, "blobs")));
    assert.ok(fs.existsSync(path.join(wsDir, "vectors", `vectors.f32.${SPARK_EMBED_DIM}.bin`)));

    // All permanent bytes under data root
    const blobHash = ingestOut.blob_hash;
    const a = blobHash.slice(0, 2);
    const b = blobHash.slice(2, 4);
    const blobPath = path.join(wsDir, "blobs", "sha256", a, b, blobHash);
    assert.ok(fs.existsSync(blobPath), "CA blob under workspace");
    assert.ok(blobPath.startsWith(tmpRoot));
});

await check("local search hits ingested chunks", async () => {
    const found = await localSearch(tenant, product, "payment deadline 25th", {
        fetchImpl: globalThis.fetch,
    });
    assert.equal(found.local_first, true);
    assert.equal(found.vectors_dim, SPARK_EMBED_DIM);
    assert.ok(found.results.length >= 1, "expected at least one hit");
    assert.ok(
        found.results.some((r) => /25th|payment|rent/i.test(r.content)),
        "hit content should mention payment/25th",
    );
    assert.equal(found.results[0].document_id, "file_lfsmoke001");
});

await check("hermetic stub embed is dim=1024", async () => {
    const emb = await localEmbed(["hello world"], { forceStub: true });
    assert.equal(emb.dim, SPARK_EMBED_DIM);
    assert.equal(emb.vectors[0].length, SPARK_EMBED_DIM);
    assert.equal(emb.stub, true);
});

await check("flag off leaves isLocalFirst false", () => {
    process.env.SHINRAI_LOCAL_FIRST = "0";
    assert.equal(isLocalFirst(), false);
    process.env.SHINRAI_LOCAL_FIRST = "1";
});

// restore env
for (const [k, v] of Object.entries({
    SHINRAI_LOCAL_FIRST: prev.LOCAL,
    SHINRAI_DATA_ROOT: prev.ROOT,
    SIL_PRODUCT_OCR_URL: prev.OCR,
    SHINRAI_UNLIMITED_OCR_URL: prev.UNL,
    SHINRAI_SPARK_URL: prev.SPARK,
})) {
    if (v === undefined) delete process.env[k];
    else process.env[k] = v;
}

try {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
    /* best-effort */
}

await new Promise((resolve, reject) => fake.close((err) => (err ? reject(err) : resolve())));

if (failures) {
    console.error(`\n${failures} failure(s)`);
    process.exit(1);
}
console.log("\nall local-first ingest smoke checks passed");
