/**
 * asrTranscribe.test.mts — a recording is sent to the transcriber without Node's 5-minute header timeout.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The transcriber answers only when the whole recording is transcribed, and on CPU that is minutes. `fetch` (undici)
 * gives up after HeadersTimeoutError at 300 s whatever AbortSignal.timeout says, so a recording that took longer
 * than 5 minutes — every real meeting — failed with "fetch failed" (live, 2026-10-10: a 20-second clip on a busy
 * laptop). postTranscription now sends with node:http, which has no such limit; the budget is the caller's.
 * (A real 5-minute wait is proven once by hand, not in the suite.)
 */
import assert from "node:assert/strict";
import { createServer, type IncomingMessage } from "node:http";
import { readFileSync } from "node:fs";
import test from "node:test";

import { postTranscription } from "../../src/lib/asrTranscribe.ts";

function form(): FormData {
    const f = new FormData();
    f.set("tenant_id", "t1");
    f.set("language", "ja");
    f.set("file", new Blob([new Uint8Array([1, 2, 3, 4, 5])]), "call.wav");
    return f;
}

async function serve(handler: (req: IncomingMessage, body: Buffer, hit: number) => Promise<{ status: number; json?: unknown; delayMs?: number }>) {
    let hit = 0;
    const server = createServer(async (req, res) => {
        const chunks: Buffer[] = [];
        for await (const c of req) chunks.push(c as Buffer);
        hit += 1;
        const out = await handler(req, Buffer.concat(chunks), hit);
        if (out.delayMs) await new Promise((r) => setTimeout(r, out.delayMs));
        res.writeHead(out.status, { "content-type": "application/json" });
        res.end(JSON.stringify(out.json ?? {}));
    });
    await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
    const url = `http://127.0.0.1:${(server.address() as { port: number }).port}/transcribe`;
    return { url, close: () => server.closeAllConnections?.() ?? server.close(), hits: () => hit, server };
}

test("the answer comes back as a Response, with the fields and the file the transcriber was sent", async () => {
    let seen = "";
    let contentType = "";
    const s = await serve(async (req, body) => {
        contentType = String(req.headers["content-type"]);
        seen = body.toString("latin1");
        return { status: 200, json: { text: "hello", segments: [] } };
    });
    try {
        const r = await postTranscription(s.url, form, 5_000);
        assert.equal(r.status, 200);
        assert.equal(r.ok, true);
        assert.deepEqual(await r.json(), { text: "hello", segments: [] });
        assert.match(contentType, /^multipart\/form-data; boundary=/);
        for (const needle of ['name="tenant_id"', "t1", 'name="language"', "ja", 'filename="call.wav"']) {
            assert.ok(seen.includes(needle), `the transcriber should have received ${needle}`);
        }
        assert.ok(seen.includes("\u0001\u0002\u0003\u0004\u0005"), "the audio bytes arrive intact");
    } finally {
        s.close();
    }
});

test("a slow transcriber is waited for", async () => {
    const s = await serve(async () => ({ status: 200, json: { ok: true }, delayMs: 1_200 }));
    try {
        const t0 = Date.now();
        const r = await postTranscription(s.url, form, 10_000);
        assert.equal(r.status, 200);
        assert.ok(Date.now() - t0 >= 1_100);
    } finally {
        s.close();
    }
});

test("a busy transcriber (503) is retried with a fresh body until it takes the recording", async () => {
    process.env.SHINRAI_ASR_BUSY_RETRY_MS = "50";
    const bodies: string[] = [];
    const s = await serve(async (_req, body, hit) => {
        bodies.push(body.toString("latin1"));
        return hit < 3 ? { status: 503, json: { detail: "capacity reached" } } : { status: 200, json: { text: "done" } };
    });
    try {
        const r = await postTranscription(s.url, form, 5_000);
        assert.equal(r.status, 200);
        assert.equal(s.hits(), 3);
        assert.ok(bodies.every((b) => b.includes("call.wav") && b.includes("\u0001\u0002\u0003")), "every attempt carries the file");
    } finally {
        delete process.env.SHINRAI_ASR_BUSY_RETRY_MS;
        s.close();
    }
});

test("a transcriber that never answers is given up on at the caller's budget", async () => {
    const s = await serve(async () => ({ status: 200, delayMs: 30_000 }));
    try {
        const t0 = Date.now();
        await assert.rejects(postTranscription(s.url, form, 400), /timed out|abort/i);
        assert.ok(Date.now() - t0 < 3_000, "gave up at the budget, not later");
    } finally {
        s.close();
    }
});

test("a transcriber that is not there fails, it does not hang", async () => {
    await assert.rejects(postTranscription("http://127.0.0.1:1/transcribe", form, 2_000));
});

test("an error status is returned as is (the caller reads the reason)", async () => {
    const s = await serve(async () => ({ status: 422, json: { detail: "unsupported audio" } }));
    try {
        const r = await postTranscription(s.url, form, 5_000);
        assert.equal(r.status, 422);
        assert.deepEqual(await r.json(), { detail: "unsupported audio" });
    } finally {
        s.close();
    }
});

test("the long-wait guarantee is not undone: no global fetch in the transcription client", () => {
    const src = readFileSync(new URL("../../src/lib/asrTranscribe.ts", import.meta.url), "utf8");
    const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    assert.doesNotMatch(code, /\bfetch\(/, "global fetch has a 300 s header timeout that cannot be raised");
});
