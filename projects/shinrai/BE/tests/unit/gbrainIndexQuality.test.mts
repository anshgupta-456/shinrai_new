/**
 * GBrain /index forwards the W2.4 quality card (document-level, never cited).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { index } from "../../src/lib/gbrainClient.ts";

const realFetch = globalThis.fetch;
const BRAIN = "SHINRAI_BRAIN_URL";

test("index POSTs quality when the sidecar supplied a card", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const calls: { url: string; body: Record<string, unknown> }[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        calls.push({ url: String(input), body: JSON.parse(String(init?.body ?? "{}")) });
        return { ok: true, status: 200, json: async () => ({ chunks_indexed: 1 }) } as unknown as Response;
    }) as typeof fetch;
    try {
        const r = await index("t", "corporate", {
            document_id: "scan1",
            title: "scan.pdf",
            chunks: [{ index: 0, content: "Cash from operations 340.1" }],
            quality: { ocr_used: true, mean_confidence: 0.41, warnings: ["ocr_used"] },
        });
        assert.deepEqual(r, { ok: true, chunks_indexed: 1 });
        assert.match(calls[0].url, /\/index$/);
        assert.equal(calls[0].body.tenant_id, "t");
        assert.equal(calls[0].body.product, "corporate");
        assert.deepEqual(calls[0].body.quality, {
            ocr_used: true,
            mean_confidence: 0.41,
            warnings: ["ocr_used"],
        });
        assert.equal((calls[0].body.chunks as Array<{ content: string }>)[0]!.content, "Cash from operations 340.1");
    } finally {
        globalThis.fetch = realFetch;
        delete process.env[BRAIN];
    }
});

test("index omits quality when absent (pre-W2.4 body)", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const calls: Record<string, unknown>[] = [];
    globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
        calls.push(JSON.parse(String(init?.body ?? "{}")));
        return { ok: true, status: 200, json: async () => ({ chunks_indexed: 1 }) } as unknown as Response;
    }) as typeof fetch;
    try {
        await index("t", "corporate", {
            document_id: "d",
            title: "x.txt",
            chunks: [{ index: 0, content: "hi" }],
        });
        assert.ok(!("quality" in calls[0]));
        assert.ok(!("identity" in calls[0]));
    } finally {
        globalThis.fetch = realFetch;
        delete process.env[BRAIN];
    }
});
