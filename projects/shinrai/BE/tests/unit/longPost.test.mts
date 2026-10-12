// The long-wait transport the transcriber and the document parser share.
//
// Both answer only when the whole job is done. Global fetch (undici) abandons a response whose headers take over 300 s —
// whatever AbortSignal.timeout says — so a recording past five minutes failed (2026-10-10) and a document whose OCR took past
// five minutes would have failed the same way, reported as "the document parser could not be reached" and retried into the
// ground. postLongForm sends with node:http, which has no such limit; the caller's budget is the only deadline.
//
// Run: node --experimental-strip-types --test tests/unit/longPost.test.mts

import assert from "node:assert/strict";
import { createServer, type IncomingMessage } from "node:http";
import { readFileSync } from "node:fs";
import test from "node:test";

import { postLongForm } from "../../src/lib/longPost.ts";

function form(): FormData {
    const f = new FormData();
    f.set("tenant_id", "t1");
    f.set("product", "corporate");
    f.set("file", new Blob([new TextEncoder().encode("PDF-BYTES-ÅÄÖ 日本語")]), "brochure.pdf");
    return f;
}

async function serve(handler: (req: IncomingMessage, body: Buffer) => Promise<{ status: number; json?: unknown; delayMs?: number }>) {
    const server = createServer(async (req, res) => {
        const chunks: Buffer[] = [];
        for await (const c of req) chunks.push(c as Buffer);
        const out = await handler(req, Buffer.concat(chunks));
        if (out.delayMs) await new Promise((r) => setTimeout(r, out.delayMs));
        res.writeHead(out.status, { "content-type": "application/json", "x-test": "yes" });
        res.end(JSON.stringify(out.json ?? {}));
    });
    await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
    return {
        url: `http://127.0.0.1:${(server.address() as { port: number }).port}/ingest`,
        close: () => server.closeAllConnections?.() ?? server.close(),
    };
}

test("the answer comes back as a Response, and the form arrives intact", async () => {
    let seen = "";
    let contentType = "";
    const s = await serve(async (req, body) => {
        contentType = String(req.headers["content-type"]);
        seen = body.toString("utf8");
        return { status: 200, json: { chunks: [] } };
    });
    try {
        const r = await postLongForm(s.url, form(), 5_000);
        assert.equal(r.status, 200);
        assert.equal(r.ok, true);
        assert.equal(r.headers.get("x-test"), "yes", "response headers are carried over");
        assert.deepEqual(await r.json(), { chunks: [] });
        assert.match(contentType, /^multipart\/form-data; boundary=/);
        for (const needle of ['name="tenant_id"', "t1", 'name="product"', "corporate", 'filename="brochure.pdf"', "PDF-BYTES-ÅÄÖ 日本語"]) {
            assert.ok(seen.includes(needle), `the parser should have received ${needle}`);
        }
    } finally {
        s.close();
    }
});

test("a service that takes a while is waited for", async () => {
    const s = await serve(async () => ({ status: 200, json: { ok: true }, delayMs: 800 }));
    try {
        const r = await postLongForm(s.url, form(), 10_000);
        assert.deepEqual(await r.json(), { ok: true });
    } finally {
        s.close();
    }
});

test("a service that never answers is given up on at the caller's budget, and the message names the job", async () => {
    const s = await serve(async () => ({ status: 200, delayMs: 30_000 }));
    try {
        const t0 = Date.now();
        await assert.rejects(postLongForm(s.url, form(), 400, "document parsing"), /document parsing timed out after/i);
        assert.ok(Date.now() - t0 < 3_000, "gave up at the budget, not later");
    } finally {
        s.close();
    }
});

test("a service that is not there fails, it does not hang", async () => {
    await assert.rejects(postLongForm("http://127.0.0.1:1/ingest", form(), 2_000));
});

test("an error status is returned as is (the caller reads the reason)", async () => {
    const s = await serve(async () => ({ status: 422, json: { error: { en: "OCR could not process this document's pages" } } }));
    try {
        const r = await postLongForm(s.url, form(), 5_000);
        assert.equal(r.status, 422);
        assert.equal(r.ok, false);
        assert.deepEqual(await r.json(), { error: { en: "OCR could not process this document's pages" } });
    } finally {
        s.close();
    }
});

// The guarantee only holds if nobody goes back to fetch. Comments are stripped first so this text cannot trip itself.
const code = (rel: string) =>
    readFileSync(new URL(rel, import.meta.url), "utf8")
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/^\s*\/\/.*$/gm, "");

test("the document parser is never called with global fetch (it has a 300 s header timeout that cannot be raised)", () => {
    const ingest = code("../../src/routes/ingest.ts");
    assert.doesNotMatch(ingest, /fetch\(\s*`\$\{sidecarUrl\(\)\}\/ingest`/, "POST /ingest must go through postLongForm");
    assert.equal((ingest.match(/postLongForm\(\s*`\$\{sidecarUrl\(\)\}\/ingest`/g) ?? []).length, 2, "both sidecar calls use it");
});

test("the transcriber client still does not use global fetch", () => {
    assert.doesNotMatch(code("../../src/lib/asrTranscribe.ts"), /\bfetch\(/);
    assert.doesNotMatch(code("../../src/lib/longPost.ts"), /\bfetch\(/);
});

test("the parser's time budget is long enough for a long scan and can be set", () => {
    const ingest = readFileSync(new URL("../../src/routes/ingest.ts", import.meta.url), "utf8");
    assert.match(ingest, /SHINRAI_INGEST_TIMEOUT_MS/);
    assert.match(ingest, /20 \* 60_000/);
});
