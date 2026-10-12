// The PixelRAG doc lane must not lose pages, and must not render pages nothing can read.
//
// Found 2026-10-12 while looking for a way to read handwriting. As built the lane (a) renders only the first
// SHINRAI_PIXELRAG_MAX_PAGES (20) pages and returns chunks for those, and the caller then REPLACES the whole document's index with
// them whenever they are at least a third of what was there — so on a 25-page document pages 21+ silently leave the index; and (b) renders
// up to 20 pages before finding out it has no model to show them to (no vision URL, an OCR URL that nothing answers), which is why a
// finished PDF sat on "Embedding" for a minute or more. Both are silent-loss / silent-waste defects of the kind a named cap on input is.
//
// Run: node --experimental-strip-types --test tests/unit/pixelragLane.test.mts

import assert from "node:assert/strict";
import { createServer, type Server } from "node:http";
import test from "node:test";

import { pixelragDocChunks } from "../../src/lib/pixelragDoc.ts";
import { clearServedModelCache } from "../../src/lib/servedModel.ts";

const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64");
const ENV = ["SHINRAI_QWEN9B_DOC_URL", "SHINRAI_UNLIMITED_OCR_URL", "SIL_PRODUCT_OCR_URL", "SHINRAI_PIXELRAG_MAX_PAGES", "SHINRAI_QWEN9B_DOC_MODEL"] as const;

async function withEnv<T>(set: Partial<Record<(typeof ENV)[number], string>>, fn: () => Promise<T>): Promise<T> {
    const saved = Object.fromEntries(ENV.map((k) => [k, process.env[k]]));
    for (const k of ENV) delete process.env[k];
    Object.assign(process.env, set);
    clearServedModelCache();
    try {
        return await fn();
    } finally {
        for (const k of ENV) {
            if (saved[k] === undefined) delete process.env[k];
            else process.env[k] = saved[k] as string;
        }
    }
}

function listen(server: Server): Promise<number> {
    return new Promise((r) => server.listen(0, "127.0.0.1", () => r((server.address() as { port: number }).port)));
}

async function drain(req: AsyncIterable<Buffer>): Promise<void> {
    for await (const _ of req) void _;
}

/** A sidecar that renders any page and reports `pages` in the document; chunking returns one chunk per call. */
function sidecar(pages: number, log: { renders: number[] }): Server {
    return createServer(async (req, res) => {
        await drain(req);
        if (req.url === "/render") {
            log.renders.push(1);
            res.writeHead(200, { "content-type": "image/png", "x-page-count": String(pages) });
            res.end(PNG);
        } else if (req.url === "/chunk-markdown") {
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ chunks: [{ index: 0, content: "x", char_start: 0, char_end: 1, page_start: 1, page_end: 1 }] }));
        } else res.writeHead(404).end();
    });
}

function vision(log: { calls: number }): Server {
    return createServer(async (req, res) => {
        await drain(req);
        if (req.url === "/v1/models") {
            res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ data: [{ id: "v" }] }));
            return;
        }
        log.calls += 1;
        res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ choices: [{ message: { content: "page text" } }] }));
    });
}

test("a document longer than the page cap is NOT given a partial reading to replace its index with", async () => {
    const renders = { renders: [] as number[] };
    const calls = { calls: 0 };
    const sc = sidecar(25, renders);
    const vl = vision(calls);
    const [sp, vp] = [await listen(sc), await listen(vl)];
    try {
        const out = await withEnv({ SHINRAI_QWEN9B_DOC_URL: `http://127.0.0.1:${vp}/v1`, SHINRAI_PIXELRAG_MAX_PAGES: "20" }, () =>
            pixelragDocChunks(Buffer.from("%PDF"), "brochure.pdf", `http://127.0.0.1:${sp}`),
        );
        assert.equal(out, null, "20 of 25 pages is not the document");
        assert.equal(calls.calls, 0, "and the model is not spent on pages whose reading would be thrown away");
    } finally {
        sc.close();
        vl.close();
    }
});

test("a document within the cap is still read by the lane", async () => {
    const renders = { renders: [] as number[] };
    const calls = { calls: 0 };
    const sc = sidecar(3, renders);
    const vl = vision(calls);
    const [sp, vp] = [await listen(sc), await listen(vl)];
    try {
        const out = await withEnv({ SHINRAI_QWEN9B_DOC_URL: `http://127.0.0.1:${vp}/v1`, SHINRAI_PIXELRAG_MAX_PAGES: "20" }, () =>
            pixelragDocChunks(Buffer.from("%PDF"), "short.pdf", `http://127.0.0.1:${sp}`),
        );
        assert.ok(Array.isArray(out) && out.length > 0);
        assert.equal(calls.calls, 3);
    } finally {
        sc.close();
        vl.close();
    }
});

test("exactly at the cap is within it", async () => {
    const renders = { renders: [] as number[] };
    const calls = { calls: 0 };
    const sc = sidecar(2, renders);
    const vl = vision(calls);
    const [sp, vp] = [await listen(sc), await listen(vl)];
    try {
        const out = await withEnv({ SHINRAI_QWEN9B_DOC_URL: `http://127.0.0.1:${vp}/v1`, SHINRAI_PIXELRAG_MAX_PAGES: "2" }, () =>
            pixelragDocChunks(Buffer.from("%PDF"), "two.pdf", `http://127.0.0.1:${sp}`),
        );
        assert.ok(Array.isArray(out) && out.length > 0);
    } finally {
        sc.close();
        vl.close();
    }
});

test("with no vision model and no OCR service configured, no page is rendered", async () => {
    const renders = { renders: [] as number[] };
    const sc = sidecar(10, renders);
    const sp = await listen(sc);
    try {
        const out = await withEnv({}, () => pixelragDocChunks(Buffer.from("%PDF"), "a.pdf", `http://127.0.0.1:${sp}`));
        assert.equal(out, null);
        assert.equal(renders.renders.length, 0);
    } finally {
        sc.close();
    }
});

test("with an OCR service configured but not answering, and no vision model, no page is rendered either", async () => {
    const dead = createServer();
    const deadPort = await listen(dead);
    await new Promise((r) => dead.close(r));
    const renders = { renders: [] as number[] };
    const sc = sidecar(10, renders);
    const sp = await listen(sc);
    try {
        const out = await withEnv({ SHINRAI_UNLIMITED_OCR_URL: `http://127.0.0.1:${deadPort}` }, () =>
            pixelragDocChunks(Buffer.from("%PDF"), "a.pdf", `http://127.0.0.1:${sp}`),
        );
        assert.equal(out, null);
        assert.equal(renders.renders.length, 0, "it did not render 20 pages for nothing");
    } finally {
        sc.close();
    }
});
