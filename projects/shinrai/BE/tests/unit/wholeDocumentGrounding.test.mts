/**
 * wholeDocumentGrounding.test.mts — the best-matching short document is grounded WHOLE (2026-11-06).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * At most three ranked excerpts of a document reached the model, picked by resemblance to the question. In a short
 * e-mail the answer often sits in a passage that does not resemble it (the header that says who wrote it, the line
 * after the greeting). GBrain now returns the top document whole when it is short (`whole_document_chars`); grounding
 * shows it first, in reading order, every chunk its own [n] (a citation still highlights the exact passage), then
 * the ranked excerpts of OTHER documents.
 *
 * Hermetic: globalThis.fetch is mocked; no sockets.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { groundInBrain } from "../../src/lib/brainClient.ts";
import { GROUNDED_TASK_DIRECTIVE, groundedTaskDirectiveFor } from "../../src/lib/turnGates.ts";

const realFetch = globalThis.fetch;
const realWarn = console.warn;

function installFetch(body: unknown): { calls: { url: string; init: RequestInit }[]; restore: () => void } {
    const calls: { url: string; init: RequestInit }[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        calls.push({ url: String(input), init: init ?? {} });
        return { ok: true, status: 200, json: async () => body } as unknown as Response;
    }) as typeof fetch;
    console.warn = (() => {}) as typeof console.warn;
    return { calls, restore: () => { globalThis.fetch = realFetch; console.warn = realWarn; } };
}

async function withBrain<T>(body: unknown, fn: (fx: ReturnType<typeof installFetch>) => Promise<T>, env: Record<string, string> = {}): Promise<T> {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    for (const [k, v] of Object.entries(env)) process.env[k] = v;
    const fx = installFetch(body);
    try {
        return await fn(fx);
    } finally {
        fx.restore();
        delete process.env.SHINRAI_BRAIN_URL;
        for (const k of Object.keys(env)) delete process.env[k];
    }
}

function row(over: Record<string, unknown> = {}): Record<string, unknown> {
    return {
        chunk_id: "mail:chunk:0", document_id: "mail", title: "FW: pool", chunk_index: 0,
        content: "x", char_start: 0, char_end: 1, page_start: 1, page_end: 1,
        evidence_type: "chunk", table_index: null, bbox: null, score: 0.9, ...over,
    };
}

// A short e-mail in reading order: the header, the answer, the sign-off. Chunk 1 carries the chunker's overlap
// prefix ("1:12 PM\n\n"); its span covers only its own text.
const MAIL = [
    row({ chunk_id: "mail:chunk:0", chunk_index: 0, content: "From: Frank Hayden Sent: Monday 1:12 PM", char_start: 0, char_end: 39 }),
    row({ chunk_id: "mail:chunk:1", chunk_index: 1, content: "1:12 PM\n\nWe only had 22 entries, so the prize will be $66.", char_start: 41, char_end: 90 }),
    row({ chunk_id: "mail:chunk:2", chunk_index: 2, content: "Thanks, Andy", char_start: 92, char_end: 104 }),
];
const RANKED = [
    { ...MAIL[2], score: 0.95 },
    row({ chunk_id: "other:chunk:4", document_id: "other", title: "Other", chunk_index: 4, content: "Another pool, another prize.", char_end: 28, score: 0.7 }),
    { ...MAIL[0], score: 0.6 },
];
const WITH_WHOLE = { results: RANKED, whole_document: { document_id: "mail", chars: 110, chunks: MAIL } };

test("grounding asks GBrain for the top document whole (8000 characters by default)", async () => {
    await withBrain({ results: [] }, async (fx) => {
        await groundInBrain("t", "corporate", "What is the prize?");
        const body = JSON.parse(String(fx.calls[0].init.body));
        assert.equal(body.whole_document_chars, 8000);
    });
});

test("SHINRAI_BRAIN_WHOLE_DOCUMENT_CHARS sets the budget; 0 leaves the request exactly as before", async () => {
    await withBrain({ results: [] }, async (fx) => {
        await groundInBrain("t", "corporate", "q");
        assert.equal(JSON.parse(String(fx.calls[0].init.body)).whole_document_chars, 3000);
    }, { SHINRAI_BRAIN_WHOLE_DOCUMENT_CHARS: "3000" });
    await withBrain({ results: [] }, async (fx) => {
        await groundInBrain("t", "corporate", "q");
        assert.deepEqual(Object.keys(JSON.parse(String(fx.calls[0].init.body))).sort(), ["product", "query", "tenant_id", "top_k"]);
    }, { SHINRAI_BRAIN_WHOLE_DOCUMENT_CHARS: "0" });
});

test("the whole document comes first, in reading order, then other documents' ranked excerpts", async () => {
    await withBrain(WITH_WHOLE, async () => {
        const g = await groundInBrain("t", "corporate", "What is the prize?");
        assert.ok(g);
        assert.deepEqual(g.citations.map((c) => c.chunk_id), ["mail:chunk:0", "mail:chunk:1", "mail:chunk:2", "other:chunk:4"]);
        assert.deepEqual(g.citations.map((c) => c.ref), [1, 2, 3, 4]);
        // the ranked hits of the whole document are not shown twice
        assert.equal(g.contextBlock.split("Thanks, Andy").length - 1, 1);
        assert.ok(g.contextBlock.indexOf("prize will be $66") < g.contextBlock.indexOf("Another pool"));
    });
});

test("every part of the whole document is its own citation: its own span, its own text, never the overlap", async () => {
    await withBrain(WITH_WHOLE, async () => {
        const g = await groundInBrain("t", "corporate", "What is the prize?");
        assert.ok(g);
        const c2 = g.citations[1]!;
        assert.equal(c2.char_start, 41);
        assert.equal(c2.char_end, 90);
        assert.equal(c2.quote, "We only had 22 entries, so the prize will be $66.");
        assert.ok(!g.contextBlock.includes("1:12 PM\n\nWe only"), "the overlap prefix is not shown");
        assert.equal(g.textByRef?.[2], "We only had 22 entries, so the prize will be $66.");
    });
});

test("the sources block says the first document is shown whole; the best-ranked passage is marked", async () => {
    await withBrain(WITH_WHOLE, async () => {
        const g = await groundInBrain("t", "corporate", "What is the prize?");
        assert.ok(g);
        assert.match(g.contextBlock, /\[1\]–\[3\] are the best-matching document, whole and in reading order/);
        assert.ok(!g.contextBlock.includes("Excerpts are ranked: [1] is the strongest match"));
        assert.match(g.contextBlock, /\[3\] FW: pool \(p\.1\) ‹chunk · part 3\/3 · best match›\nThanks, Andy/);
        assert.match(g.contextBlock, /\[4\] Other \(p\.1\) ‹chunk · rank 1\/1›\nAnother pool/);
        assert.deepEqual(g.wholeDocument, { document_id: "mail", first: 1, last: 3 });
    });
});

test("without a whole document the sources block is unchanged", async () => {
    await withBrain({ results: RANKED }, async () => {
        const g = await groundInBrain("t", "corporate", "What is the prize?");
        assert.ok(g);
        assert.match(g.contextBlock, /Excerpts are ranked: \[1\] is the strongest match\. Prefer it unless it plainly does not answer the question\./);
        assert.match(g.contextBlock, /\[1\] FW: pool \(p\.1\) ‹chunk · rank 1\/3›\nThanks, Andy/);
        assert.equal(g.wholeDocument, undefined);
    });
});

test("a whole document that is not the top-ranked one is ignored", async () => {
    await withBrain({ results: RANKED, whole_document: { document_id: "other", chars: 28, chunks: [RANKED[1]] } }, async () => {
        const g = await groundInBrain("t", "corporate", "q");
        assert.ok(g);
        assert.equal(g.wholeDocument, undefined);
        assert.deepEqual(g.citations.map((c) => c.chunk_id), ["mail:chunk:2", "other:chunk:4", "mail:chunk:0"]);
    });
});

test("a malformed whole document is dropped and the ranked excerpts still ground the turn", async () => {
    const bad = { results: RANKED, whole_document: { document_id: "mail", chars: 1, chunks: [{ ...MAIL[0], chunk_id: 7 }] } };
    await withBrain(bad, async () => {
        const g = await groundInBrain("t", "corporate", "q");
        assert.ok(g);
        assert.equal(g.wholeDocument, undefined);
        assert.equal(g.citations.length, 3);
    });
});

test("a whole document whose parts belong to another document is dropped", async () => {
    const mixed = { results: RANKED, whole_document: { document_id: "mail", chars: 1, chunks: [MAIL[0], RANKED[1]] } };
    await withBrain(mixed, async () => {
        const g = await groundInBrain("t", "corporate", "q");
        assert.ok(g);
        assert.equal(g.wholeDocument, undefined);
    });
});

test("the task directive matches what the model was shown", () => {
    assert.equal(groundedTaskDirectiveFor(null), null);
    assert.equal(groundedTaskDirectiveFor({ contextBlock: "x" }), GROUNDED_TASK_DIRECTIVE);
    const whole = groundedTaskDirectiveFor({ contextBlock: "x", wholeDocument: { document_id: "mail", first: 1, last: 3 } });
    assert.ok(whole);
    assert.ok(!whole.includes("[1] is the strongest match"));
    assert.match(whole, /\[1\]–\[3\] are the best-matching document, whole and in reading order/);
    // everything else in the directive is the same
    for (const line of ["Do not invent.", "lead with that value", "Do not open with a table"]) assert.ok(whole.includes(line), line);
});

test("table-neighbour hit numbers follow the order shown, not GBrain's ranked order", async () => {
    // GBrain numbered the table hit [3] (third ranked result = mail:chunk:0); shown whole, that chunk is [1].
    const body = {
        ...WITH_WHOLE,
        table_neighbours: [{
            document_id: "mail", table_id: 0, section_path: "", hit_refs: [3],
            rows: [{ row_index: 0, content: "June MB + 11.25", hit: false }, { row_index: 1, content: "July MB + 11.00", hit: true }],
            truncated: false,
        }],
    };
    await withBrain(body, async () => {
        const g = await groundInBrain("t", "corporate", "q");
        assert.ok(g);
        assert.match(g.contextBlock, /June MB \+ 11\.25\n\[1\] July MB \+ 11\.00/);
        assert.ok(!g.contextBlock.includes("[3] July"));
    });
});

test("a long part of a whole document is shown whole, not clipped like a ranked excerpt", async () => {
    const long = "Line of the quoted message. ".repeat(80) + "The introducer is Ambassador Frank G. Wisner.";
    const part = row({ chunk_id: "mail:chunk:5", chunk_index: 5, content: long, char_start: 0, char_end: long.length });
    await withBrain({ results: [part], whole_document: { document_id: "mail", chars: long.length, chunks: [part] } }, async () => {
        const g = await groundInBrain("t", "corporate", "Who introduces the Secretary?");
        assert.ok(g);
        assert.ok(long.length > 1200);
        assert.match(g.contextBlock, /The introducer is Ambassador Frank G\. Wisner\./);
    });
});

test("page-vision hits are the RANKED hits, in rank order, with the citation numbers shown", async () => {
    await withBrain(WITH_WHOLE, async () => {
        const g = await groundInBrain("t", "corporate", "What is the prize?");
        assert.ok(g);
        // ranked: mail:chunk:2 (shown [3]), other:chunk:4 (shown [4]), mail:chunk:0 (shown [1]); the unranked part [2] is not a hit
        assert.deepEqual(g.retrievalHits.map((h) => [h.document_id, h.ref, h.rank]), [["mail", 3, 1], ["other", 4, 2], ["mail", 1, 3]]);
    });
});

test("without a whole document the page-vision hits are numbered as before", async () => {
    await withBrain({ results: RANKED }, async () => {
        const g = await groundInBrain("t", "corporate", "q");
        assert.ok(g);
        assert.deepEqual(g.retrievalHits.map((h) => [h.ref, h.rank]), [[1, 1], [2, 2], [3, 3]]);
    });
});
