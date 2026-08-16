/**
 * local-first-ingest.live.mjs — live prove against real Unlimited-OCR + Spark embed.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Requires:
 *   SHINRAI_LOCAL_FIRST_LIVE=1
 *   SHINRAI_SPARK_URL          (e.g. http://127.0.0.1:8900)
 *   SIL_PRODUCT_OCR_URL or SHINRAI_UNLIMITED_OCR_URL  (…/v1/parse — never /v1/ocr)
 *   SHINRAI_DATA_ROOT          (machine that owns the bytes)
 *
 * Asserts: CA blob + index + 1024-d vectors only under data root; search hits;
 * extract.not_spark_ocr; never called Spark /v1/ocr.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
    assertNotSparkOcr,
    isLocalFirst,
    localIngest,
    localSearch,
    SPARK_EMBED_DIM,
    workspaceIdFor,
} from "../src/lib/localFirst/index.ts";

const here = path.dirname(fileURLToPath(import.meta.url));

const live = (process.env.SHINRAI_LOCAL_FIRST_LIVE || "").trim() === "1";
if (!live) {
    console.error("Set SHINRAI_LOCAL_FIRST_LIVE=1 to run the live prove (refuses accidental CI).");
    process.exit(2);
}

const spark = (process.env.SHINRAI_SPARK_URL || "").trim().replace(/\/$/, "");
const ocr = (
    (process.env.SIL_PRODUCT_OCR_URL || "").trim() ||
    (process.env.SHINRAI_UNLIMITED_OCR_URL || "").trim()
).replace(/\/$/, "");

if (!spark) {
    console.error("SHINRAI_SPARK_URL required for live prove");
    process.exit(2);
}
if (!ocr) {
    console.error("SIL_PRODUCT_OCR_URL or SHINRAI_UNLIMITED_OCR_URL required");
    process.exit(2);
}
assertNotSparkOcr(ocr);

let dataRoot = (process.env.SHINRAI_DATA_ROOT || "").trim();
const ownedRoot = !dataRoot;
if (!dataRoot) {
    dataRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-live-"));
}

process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_SPARK_URL = spark;
if (!(process.env.SIL_PRODUCT_OCR_URL || "").trim()) {
    process.env.SIL_PRODUCT_OCR_URL = ocr;
}

const evidencePath =
    (process.env.SHINRAI_LOCAL_FIRST_EVIDENCE || "").trim() ||
    path.join(dataRoot, "local-first-live-evidence.json");

const report = {
    programme: "core-local-first-live-prove",
    generated_at: new Date().toISOString(),
    spark_url: spark,
    ocr_url: ocr,
    data_root: dataRoot,
    host: os.hostname(),
    checks: [],
    ok: false,
};

let failures = 0;
async function check(name, fn) {
    try {
        const detail = await fn();
        report.checks.push({ name, ok: true, detail: detail || "" });
        console.log(`  ✓ ${name}${detail ? " — " + detail : ""}`);
    } catch (err) {
        failures += 1;
        const msg = err instanceof Error ? err.message : String(err);
        report.checks.push({ name, ok: false, detail: msg.slice(0, 400) });
        console.error(`  ✗ ${name}:`, msg);
    }
}

console.log("local-first-ingest.live");
console.log(`  spark=${spark}`);
console.log(`  ocr=${ocr}`);
console.log(`  data_root=${dataRoot}`);

await check("flag_on", () => {
    assert.equal(isLocalFirst(), true);
    return "SHINRAI_LOCAL_FIRST=1";
});

await check("spark_health", async () => {
    const res = await fetch(`${spark}/health/ready`, { signal: AbortSignal.timeout(15_000) });
    assert.equal(res.ok, true, `health HTTP ${res.status}`);
    const body = await res.json();
    assert.equal(body.status, "ok", JSON.stringify(body).slice(0, 120));
    return "status=ok";
});

await check("ocr_not_spark_v1", () => {
    assertNotSparkOcr(ocr);
    assert.ok(!/\/v1\/ocr(\b|$|\?)/i.test(ocr) || /parse/i.test(ocr));
    return "P5-C4 held";
});

const tenant = "t-lf-live";
const product = "corporate";
// Real Unlimited-OCR expects image/PDF — plain .txt hits a convert() error upstream.
// Prefer a PNG fixture when present; else synthesize a minimal 1×1 (OCR may return empty)
// — operators should place tests/fixtures/live-payment.png for a rich prove.
const fixturePng = path.join(here, "fixtures", "live-payment.png");
let docBytes;
let filename = "live-payment.png";
if (fs.existsSync(fixturePng)) {
    docBytes = fs.readFileSync(fixturePng);
} else {
    docBytes = Buffer.from(
        "iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAFUlEQVR42mP8z8BQz0AEYBxVSF+FABJADveWkH6oAAAAAElFTkSuQmCC",
        "base64",
    );
}

let ingestOut;
await check("live_ingest", async () => {
    ingestOut = await localIngest({
        tenant,
        product,
        bytes: docBytes,
        filename,
        docId: "file_lflive001",
        // force live HTTP — do not stub
        forceStub: false,
    });
    assert.equal(ingestOut.local_first, true);
    assert.equal(ingestOut.gbrain_written, false);
    assert.equal(ingestOut.server_blob_written, false);
    assert.equal(ingestOut.vectors_dim, SPARK_EMBED_DIM);
    assert.equal(ingestOut.extract.not_spark_ocr, true);
    assert.equal(ingestOut.extract.stub, false, "OCR must be live (not stub)");
    assert.equal(ingestOut.embed.stub, false, "embed must be live (not stub)");
    assert.ok(ingestOut.chunks_indexed >= 1);
    assert.equal(ingestOut.embed.dim, SPARK_EMBED_DIM);
    return `chunks=${ingestOut.chunks_indexed} ocr=${ingestOut.extract.backend} emb=${ingestOut.embed.backend}`;
});

await check("bytes_under_data_root", () => {
    const wsId = workspaceIdFor(tenant, product);
    assert.equal(ingestOut.workspace_id, wsId);
    const wsDir = path.join(dataRoot, "workspaces", wsId);
    assert.ok(fs.existsSync(wsDir));
    const blobHash = ingestOut.blob_hash;
    const blobPath = path.join(
        wsDir,
        "blobs",
        "sha256",
        blobHash.slice(0, 2),
        blobHash.slice(2, 4),
        blobHash,
    );
    assert.ok(fs.existsSync(blobPath), "CA blob missing");
    assert.ok(path.resolve(blobPath).startsWith(path.resolve(dataRoot)));
    assert.ok(fs.existsSync(path.join(wsDir, "index.db")));
    assert.ok(
        fs.existsSync(path.join(wsDir, "vectors", `vectors.f32.${SPARK_EMBED_DIM}.bin`)),
    );
    return `workspace=${wsId}`;
});

await check("live_search", async () => {
    const found = await localSearch(tenant, product, "payment deadline 25th", {
        forceStub: false,
    });
    assert.equal(found.local_first, true);
    assert.equal(found.vectors_dim, SPARK_EMBED_DIM);
    assert.ok(found.results.length >= 1, "expected ≥1 hit");
    assert.ok(
        found.results.some((r) => /25|payment|rent|支払/i.test(r.content)),
        "hit should mention payment/25",
    );
    return `hits=${found.results.length} backend=${found.embed_backend}`;
});

report.ok = failures === 0;
report.ingest = ingestOut
    ? {
          workspace_id: ingestOut.workspace_id,
          chunks_indexed: ingestOut.chunks_indexed,
          vectors_dim: ingestOut.vectors_dim,
          extract: ingestOut.extract,
          embed: ingestOut.embed,
      }
    : null;

fs.mkdirSync(path.dirname(evidencePath), { recursive: true });
fs.writeFileSync(evidencePath, JSON.stringify(report, null, 2) + "\n");
console.log(`\nevidence → ${evidencePath}`);
console.log(`ok=${report.ok}`);

if (ownedRoot && failures === 0) {
    try {
        fs.rmSync(dataRoot, { recursive: true, force: true });
    } catch {
        /* keep on failure for debug */
    }
}

process.exit(failures ? 1 : 0);
