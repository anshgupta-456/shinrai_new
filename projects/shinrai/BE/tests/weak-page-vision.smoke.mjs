/**
 * weak-page-vision.smoke.mjs — pages the OCR distrusts are read by the vision model and ADDED to the index.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A handwritten deck was read in full and came back garbled ("Heuard" for "Reward"). The card now names the weak pages
 * (quality.low_confidence_pages); this lane reads exactly those with the vision model. The point of the test is what it does NOT do: it
 * never replaces the deterministic chunks (their boxes are the citation substrate) and a model that is down never fails the document.
 * Real routes, store and job; fake sidecar, Brain and vision model.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-wpv-"));
process.env.SHINRAI_DB_PATH = join(dir, "wpv.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const JWT_SECRET = "w".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
for (const k of ["SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_INGEST_IDENTITY_LLM", "SHINRAI_FASTLANE_URL", "SHINRAI_UNLIMITED_OCR_URL", "SIL_PRODUCT_OCR_URL", "SHINRAI_QWEN9B_DOC_URL", "SHINRAI_WEAK_PAGE_VISION_URL"]) {
    delete process.env[k];
}
process.env.SHINRAI_DOC_LANE = "none";

const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64");
const GARBLED = "k.tempealure 9q'e IHEN Fever and Cough snderstanel Dedt Hobems";

const world = { quality: {}, visionDown: false, renders: [], indexBodies: [], visionCalls: 0 };
const readAll = async (req) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    return Buffer.concat(chunks);
};

// One fake server plays the parser sidecar and the Brain; another plays the vision model.
const fake = createServer(async (req, res) => {
    const raw = await readAll(req);
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (req.method === "POST" && req.url === "/ingest") {
        return send({
            source_kind: "ocr",
            page_count: 3,
            ocr_used: true,
            regions: [{ page_number: 2, bbox: [10, 10, 200, 80], content: GARBLED }],
            quality: world.quality,
            chunks: [
                { index: 0, content: "Reinforcement Learning notes cover page", char_start: 0, char_end: 39, page_start: 1, page_end: 1 },
                { index: 1, content: GARBLED, char_start: 41, char_end: 41 + GARBLED.length, page_start: 2, page_end: 2 },
                { index: 2, content: "Heulard policy Qleaening notes", char_start: 110, char_end: 140, page_start: 3, page_end: 3 },
            ],
        });
    }
    if (req.method === "POST" && req.url === "/render") {
        const m = /name="page"\r\n\r\n(\d+)/.exec(raw.toString("latin1"));
        world.renders.push(m ? Number(m[1]) : -1);
        res.writeHead(200, { "content-type": "image/png", "x-page-count": "3" });
        return res.end(PNG);
    }
    if (req.method === "POST" && req.url === "/chunk-markdown") {
        const md = String(JSON.parse(raw.toString()).markdown ?? "");
        return send({ chunks: [{ index: 0, content: md, char_start: 0, char_end: md.length, page_start: 1, page_end: 1 }] });
    }
    if (req.method === "POST" && req.url === "/index") {
        world.indexBodies.push(JSON.parse(raw.toString()));
        return send({ ok: true, chunks_indexed: JSON.parse(raw.toString()).chunks?.length ?? 0 });
    }
    send({ error: "unknown" }, 404);
});
const vision = createServer(async (req, res) => {
    const raw = await readAll(req);
    if (req.url === "/v1/models") {
        res.writeHead(200, { "content-type": "application/json" });
        return res.end(JSON.stringify({ data: [{ id: "fake-vision" }] }));
    }
    world.visionCalls += 1;
    if (world.visionDown) return res.writeHead(503).end("down");
    const text = JSON.parse(raw.toString()).messages.at(-1).content.find((p) => p.type === "text").text;
    const page = /page (\d+)/i.exec(text)?.[1];
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ choices: [{ message: { content: `Rule-based systems, page ${page}: if temperature > 99 then fever.` } }] }));
});
await Promise.all([new Promise((r) => fake.listen(0, "127.0.0.1", r)), new Promise((r) => vision.listen(0, "127.0.0.1", r))]);
const base = `http://127.0.0.1:${fake.address().port}`;
const visionBase = `http://127.0.0.1:${vision.address().port}/v1`;
process.env.SHINRAI_INGEST_URL = base;
process.env.SHINRAI_BRAIN_URL = base;

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");

const TENANT = "tenant-wpv";
const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${app.address().port}`;
const auth = { Authorization: `Bearer ${jwt.sign({ sub: TENANT, scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" })}`, "x-shinrai-product": "corporate" };
const ns = () => getDb().open(TENANT, "corporate");
const meta = (id) => JSON.parse(ns().getFile(id)?.meta || "{}");
const settle = async (pred, what) => {
    for (let i = 0; i < 600; i++) {
        if (pred()) return;
        await new Promise((r) => setTimeout(r, 25));
    }
    assert.fail(`timed out waiting for ${what}`);
};
async function upload(name) {
    world.indexBodies.length = 0;
    world.renders.length = 0;
    world.visionCalls = 0;
    const r = await fetch(`${BE}/agent/ingest?async=1&filename=${encodeURIComponent(name)}`, {
        method: "POST",
        headers: { ...auth, "content-type": "application/pdf" },
        body: Buffer.from(`%PDF-1.4 fake ${name}`),
    });
    assert.ok([201, 202].includes(r.status), `upload answered ${r.status}`);
    const id = (await r.json()).file.file_id;
    await settle(() => meta(id).status === "done" || meta(id).status === "failed", `${name} to settle`);
    return id;
}
const indexed = () => world.indexBodies.at(-1)?.chunks ?? [];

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

console.log("weak-page-vision.smoke");

await check("off by default: no model is asked and only the deterministic chunks are indexed", async () => {
    world.quality = { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], low_confidence_pages: [2, 3] };
    const id = await upload("off.pdf");
    assert.equal(meta(id).status, "done");
    assert.equal(world.visionCalls, 0);
    assert.deepEqual(world.renders, []);
    assert.equal(indexed().length, 3);
    assert.equal(meta(id).quality.vision_read_pages, undefined);
});

process.env.SHINRAI_WEAK_PAGE_VISION_URL = visionBase;

await check("the weak pages are read and ADDED: every deterministic chunk is still there, with its box", async () => {
    world.quality = { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], low_confidence_pages: [2, 3] };
    const id = await upload("hand.pdf");
    assert.equal(meta(id).status, "done");
    assert.deepEqual(world.renders, [2, 3], "only the weak pages are rendered");
    const chunks = indexed();
    assert.equal(chunks.length, 5, "3 deterministic + 2 vision");
    const det = chunks.slice(0, 3);
    assert.equal(det[0].content, "Reinforcement Learning notes cover page", "nothing replaced");
    assert.equal(det[1].content, GARBLED, "the garbled reading is kept — it is the citation substrate");
    assert.deepEqual(det[1].bbox, [10, 10, 200, 80], "its box is unchanged");
    const vis = chunks.slice(3);
    assert.deepEqual(vis.map((c) => c.page_start), [2, 3]);
    assert.match(vis[0].content, /Rule-based systems, page 2/);
    assert.equal(vis[0].meta.source_lane, "qwen9b");
    assert.ok(vis[0].char_start > det[2].char_end, "its span starts after the last deterministic one");
    assert.deepEqual(meta(id).quality.vision_read_pages, [2, 3]);
    const extract = meta(id).extracted_text;
    assert.match(extract, /Rule-based systems, page 3/);
    assert.match(extract, /Reinforcement Learning notes cover page/, "a page the OCR was sure of keeps its text in the extract");
    assert.doesNotMatch(extract, /Heulard policy/, "the garbled OCR of a page the vision model re-read leaves the EXTRACT (it stays in the index)");
    assert.ok(extract.indexOf("cover page") < extract.indexOf("page 2") && extract.indexOf("page 2") < extract.indexOf("page 3"), "in page order");
});

await check("a page the OCR was happy with is never sent to the model", async () => {
    world.quality = { ocr_used: true, warnings: ["ocr_used"], low_confidence_pages: [] };
    await upload("printed.pdf");
    assert.equal(world.visionCalls, 0);
    assert.equal(indexed().length, 3);
});

await check("a model that is down never fails the document: it is indexed as the parser read it", async () => {
    world.quality = { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], low_confidence_pages: [2, 3] };
    world.visionDown = true;
    const id = await upload("down.pdf");
    world.visionDown = false;
    assert.equal(meta(id).status, "done");
    assert.equal(indexed().length, 3);
    assert.equal(meta(id).quality.vision_read_pages, undefined, "nothing is claimed that was not read");
    assert.deepEqual(world.renders, [2], "and the pass stopped at the first failure");
});

await check("a re-read goes through the same lane (Read again on a handwritten document)", async () => {
    world.quality = { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], low_confidence_pages: [3] };
    const id = await upload("again.pdf");
    assert.deepEqual(meta(id).quality.vision_read_pages, [3]);
    world.indexBodies.length = 0;
    const r = await fetch(`${BE}/agent/files/${id}/reread`, { method: "POST", headers: auth });
    assert.equal(r.status, 202);
    await settle(() => world.indexBodies.length > 0 && meta(id).status === "done", "the second reading");
    assert.equal(indexed().length, 4);
});

app.close();
fake.close();
vision.close();
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nweak-page-vision.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nweak-page-vision.smoke: ALL GREEN");
process.exit(0);
