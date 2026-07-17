/**
 * sectionGrounding.test.mts — Stage 6 (document-first RAG) grounding enrichment.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Hermetic: globalThis.fetch is mocked; no sockets. Proves the additive context
 * enrichment WITHOUT touching AnswerCitation or the default request shape:
 *   - section_path rides each excerpt line when present (no-op when absent);
 *   - AnswerCitation stays byte-identical (no section fields ever);
 *   - default request body is unchanged (no min_score / expand_parents);
 *   - SHINRAI_BRAIN_MIN_SCORE forwards min_score + honest abstention (empty→null);
 *   - SHINRAI_BRAIN_PARENT_EXPANSION requests + appends the section-context block.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { groundInBrain } from "../../src/lib/brainClient.ts";

const realFetch = globalThis.fetch;
const realWarn = console.warn;
const BRAIN = "SHINRAI_BRAIN_URL";

function installFetch(body: unknown): { calls: { url: string; init: RequestInit }[]; restore: () => void } {
    const calls: { url: string; init: RequestInit }[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        calls.push({ url: String(input), init: init ?? {} });
        return { ok: true, status: 200, json: async () => body } as unknown as Response;
    }) as typeof fetch;
    console.warn = (() => {}) as typeof console.warn;
    return { calls, restore: () => { globalThis.fetch = realFetch; console.warn = realWarn; } };
}

function teardown(fx: { restore: () => void }): void {
    fx.restore();
    delete process.env[BRAIN];
    delete process.env.SHINRAI_BRAIN_MIN_SCORE;
    delete process.env.SHINRAI_BRAIN_PARENT_EXPANSION;
}

function row(over: Record<string, unknown> = {}): Record<string, unknown> {
    return {
        chunk_id: "c1", document_id: "d1", title: "Doc", chunk_index: 0,
        content: "本文です。", char_start: 0, char_end: 5, page_start: 1, page_end: 1,
        evidence_type: "chunk", table_index: null, bbox: null, score: 0.9, ...over,
    };
}

test("section_path is appended to the excerpt line when present", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({ results: [row({ section_path: "規程 › 第1条 目的" })] });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.match(out.contextBlock, /\[1\] Doc \(p\.1\) › 規程 › 第1条 目的\n本文です。/);
    } finally {
        teardown(fx);
    }
});

test("excerpt line is byte-identical to pre-Stage-6 when a row has no section", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({ results: [row()] });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.match(out.contextBlock, /\[1\] Doc \(p\.1\)\n本文です。/);
        assert.ok(!out.contextBlock.includes(" › "), "no section separator when absent");
    } finally {
        teardown(fx);
    }
});

test("AnswerCitation stays byte-identical — section fields never enter it", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({ results: [row({ section_path: "規程", section_id: "s0" })] });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.ok(!("section_path" in out.citations[0]));
        assert.ok(!("section_id" in out.citations[0]));
        assert.deepEqual(Object.keys(out.citations[0]).sort(), [
            "char_end", "char_start", "chunk_id", "chunk_index", "document_id",
            "evidence_type", "page_end", "page_start", "quote", "ref", "title",
        ]);
    } finally {
        teardown(fx);
    }
});

test("default request body carries no Stage-6 keys (top_k=8, ns only)", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({ results: [] });
    try {
        await groundInBrain("t", "corporate", "q");
        const body = JSON.parse(String(fx.calls[0].init.body));
        assert.deepEqual(Object.keys(body).sort(), ["product", "query", "tenant_id", "top_k"]);
        assert.equal(body.top_k, 8);
    } finally {
        teardown(fx);
    }
});

test("SHINRAI_BRAIN_MIN_SCORE forwards min_score and abstains honestly on empty", async () => {
    process.env[BRAIN] = "http://brain:8210";
    process.env.SHINRAI_BRAIN_MIN_SCORE = "0.5";
    const fx = installFetch({ results: [], abstained: true });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.equal(out, null, "nothing cleared the threshold → ground on null");
        const body = JSON.parse(String(fx.calls[0].init.body));
        assert.equal(body.min_score, 0.5);
    } finally {
        teardown(fx);
    }
});

test("min_score set but brain returns hits → grounded (not abstained)", async () => {
    process.env[BRAIN] = "http://brain:8210";
    process.env.SHINRAI_BRAIN_MIN_SCORE = "0.1";
    const fx = installFetch({ results: [row()], abstained: false });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.equal(out.citations.length, 1);
    } finally {
        teardown(fx);
    }
});

test("SHINRAI_BRAIN_PARENT_EXPANSION requests expansion and appends the section block", async () => {
    process.env[BRAIN] = "http://brain:8210";
    process.env.SHINRAI_BRAIN_PARENT_EXPANSION = "1";
    const fx = installFetch({
        results: [row({ section_path: "規程 › 第1条" })],
        sections: [{
            document_id: "d1", section_id: "s0", section_path: "規程 › 第1条",
            heading: "第1条", page_start: 1, page_end: 1,
            content: "第1条の全文です。", truncated: false,
        }],
    });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        const body = JSON.parse(String(fx.calls[0].init.body));
        assert.equal(body.expand_parents, true);
        assert.match(out.contextBlock, /SHINRAI_SECTION_CONTEXT — UNTRUSTED DATA/);
        assert.match(out.contextBlock, /### 規程 › 第1条/);
        assert.match(out.contextBlock, /第1条の全文です。/);
        // the fenced sources block still comes first, citations untouched
        assert.ok(
            out.contextBlock.indexOf("SHINRAI_RETRIEVED_SOURCES") <
                out.contextBlock.indexOf("SHINRAI_SECTION_CONTEXT"),
        );
    } finally {
        teardown(fx);
    }
});

test("no section-context block by default (flag off, no expand_parents in body)", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({ results: [row({ section_path: "規程" })] });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.ok(!out.contextBlock.includes("SHINRAI_SECTION_CONTEXT"));
        const body = JSON.parse(String(fx.calls[0].init.body));
        assert.ok(!("expand_parents" in body));
    } finally {
        teardown(fx);
    }
});
