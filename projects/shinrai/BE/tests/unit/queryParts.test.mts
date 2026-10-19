/**
 * queryParts.test.mts — a message with two separate questions is searched as two questions.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found live 2026-10-16: "In the TPC placement brochure, what is the website on the Contact Us page and what share of the CSE batch
 * specializes in AI&ML?" retrieved six passages, ALL about the specialisation chart; the contact half found nothing (asked alone it
 * finds page 25 first), so the Assistant answered one half and said it could not find the other. One embedding of a two-topic sentence
 * lands between the topics and the stronger one wins.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import type { BrainResult, GroundedSearch } from "../../src/lib/gbrainClient.ts";
import { interleaveGrounded, splitCompoundQuestion } from "../../src/lib/queryParts.ts";

test("the brochure question splits in two, each part keeping the scope of the first", () => {
    const q = "In the TPC placement brochure, what is the website on the Contact Us page and what share of the CSE batch specializes in AI&ML?";
    assert.deepEqual(splitCompoundQuestion(q), [
        "In the TPC placement brochure, what is the website on the Contact Us page",
        "In the TPC placement brochure, what share of the CSE batch specializes in AI&ML?",
    ]);
});

test("separate question marks split; a scope phrase is added only to parts that lack one", () => {
    assert.deepEqual(splitCompoundQuestion("What is the PO number? Who signed the invoice?"), ["What is the PO number?", "Who signed the invoice?"]);
    assert.deepEqual(splitCompoundQuestion("In the Orion review, who owns the vendor call? And where is the pilot moving?"), [
        "In the Orion review, who owns the vendor call?",
        "In the Orion review, And where is the pilot moving?".replace("And where", "where"),
    ]);
    assert.deepEqual(splitCompoundQuestion("From the invoice, what is the total? In the contract, what is the term?"), [
        "From the invoice, what is the total?",
        "In the contract, what is the term?",
    ]);
});

test("a question with one ask is returned untouched, however many 'and's it has", () => {
    for (const q of [
        "What is the website on the Contact Us page and the phone number?",
        "Compare revenue and cost for Q3",
        "Summarize the Orion project review and the support contract",
        "who is the vice chancellor of DU",
        "What are the payment terms and warranty period in the Quasar-9 purchase order 4471?",
        "業務委託契約書の有効期間と委託料を教えてください？",
        "",
        "   ",
    ]) {
        assert.deepEqual(splitCompoundQuestion(q), q.trim() ? [q.trim()] : [], q);
    }
});

test("fragments too short to be questions are not split", () => {
    assert.deepEqual(splitCompoundQuestion("what? why?"), ["what? why?"]);
    assert.deepEqual(splitCompoundQuestion("Is it ready? Yes."), ["Is it ready? Yes."]);
});

test("'who … and what …' splits; at most three parts are searched", () => {
    assert.deepEqual(splitCompoundQuestion("who approved order 4471 and what was the delivery date"), ["who approved order 4471", "what was the delivery date"]);
    const four = splitCompoundQuestion("What is A thing? What is B thing? What is C thing? What is D thing?");
    assert.equal(four.length, 3);
});

// ── merging ──────────────────────────────────────────────────────────────────
const row = (id: string, doc = "d1"): BrainResult => ({ chunk_id: id, document_id: doc, title: doc, content: id, score: 1, page_start: 1, page_end: 1 }) as BrainResult;
const gs = (ids: string[], extra: Partial<GroundedSearch> = {}): GroundedSearch => ({ results: ids.map((i) => row(i)), sections: [], tableNeighbours: [], abstained: ids.length === 0, ...extra });

test("results are interleaved so every question is represented, deduplicated, and capped", () => {
    const out = interleaveGrounded([gs(["a1", "a2", "a3", "a4"]), gs(["b1", "b2", "a2", "b3"])], 6);
    assert.deepEqual(out.results.map((r) => r.chunk_id), ["a1", "b1", "a2", "b2", "a3", "a4"]); // a2 appears in both lists once; rank 3 gives a4 before b3 and the cap is reached
    assert.equal(interleaveGrounded([gs(["a1", "a2", "a3"]), gs(["b1", "b2", "b3"])], 4).results.length, 4);
});

test("a part that found nothing does not erase the part that did; all empty abstains; all failed fails", () => {
    const some = interleaveGrounded([gs([]), gs(["b1"])], 6);
    assert.deepEqual(some.results.map((r) => r.chunk_id), ["b1"]);
    assert.equal(some.abstained, false);
    assert.equal(interleaveGrounded([gs([]), gs([])], 6).abstained, true);
    assert.equal(interleaveGrounded([gs([], { failed: true }), gs([], { failed: true })], 6).failed, true);
    assert.notEqual(interleaveGrounded([gs([], { failed: true }), gs(["b1"])], 6).failed, true);
});

test("parent sections are kept once; table neighbours are dropped (their [n] refs belong to one ranking)", () => {
    const sec = { document_id: "d1", section_id: "s1", section_path: "A", heading: "A", page_start: 1, page_end: 1, content: "x", truncated: false };
    const nb = { document_id: "d1", table_id: 0, section_path: "A", hit_refs: [1], rows: [], truncated: false };
    const out = interleaveGrounded([gs(["a1"], { sections: [sec], tableNeighbours: [nb] }), gs(["b1"], { sections: [sec] })], 6);
    assert.equal(out.sections.length, 1);
    assert.deepEqual(out.tableNeighbours, []);
});

// ── wired into grounding ─────────────────────────────────────────────────────
import { groundInBrain } from "../../src/lib/brainClient.ts";

function searchRow(id: string, title: string, content: string, score = 0.9): Record<string, unknown> {
    return { chunk_id: id, document_id: `doc-${title}`, title, chunk_index: 0, content, char_start: 0, char_end: content.length, page_start: 1, page_end: 1, evidence_type: "chunk", table_index: null, bbox: null, score };
}

async function withBrain<T>(fn: (calls: string[]) => Promise<T>): Promise<T> {
    const realFetch = globalThis.fetch;
    const realWarn = console.warn;
    const prior = process.env.SHINRAI_BRAIN_URL;
    process.env.SHINRAI_BRAIN_URL = "http://brain.test";
    const calls: string[] = [];
    globalThis.fetch = (async (_url: RequestInfo | URL, init?: RequestInit) => {
        const q = String((JSON.parse(String(init?.body ?? "{}")) as { query?: string }).query ?? "");
        calls.push(q);
        const rows = /website|contact/i.test(q) ? [searchRow("c1", "brochure", "Our Website: https://tnpfot.du.ac.in/")] : [searchRow("s1", "brochure", "CSE AI&ML 73%"), searchRow("s2", "brochure", "ECE AI&ML 38%")];
        return { ok: true, status: 200, json: async () => ({ results: rows }) } as unknown as Response;
    }) as typeof fetch;
    console.warn = (() => {}) as typeof console.warn;
    try {
        return await fn(calls);
    } finally {
        globalThis.fetch = realFetch;
        console.warn = realWarn;
        if (prior === undefined) delete process.env.SHINRAI_BRAIN_URL;
        else process.env.SHINRAI_BRAIN_URL = prior;
    }
}

test("a two-question message is searched as two questions and both answers reach the model", async () => {
    await withBrain(async (calls) => {
        const out = await groundInBrain("t", "corporate", "In the brochure, what is the website on the Contact Us page and what share of the CSE batch specializes in AI&ML?");
        assert.equal(calls.length, 2, "one search per question");
        assert.match(calls[0], /website/);
        assert.match(calls[1], /^In the brochure, what share of the CSE batch/);
        const ctx = JSON.stringify(out);
        assert.ok(ctx.includes("tnpfot.du.ac.in"), "the contact half is in the grounding");
        assert.ok(ctx.includes("AI&ML 73%"), "and so is the chart half");
    });
});

test("a single-question message is still ONE search with the original text", async () => {
    await withBrain(async (calls) => {
        await groundInBrain("t", "corporate", "What is the website on the Contact Us page and the phone number?");
        assert.deepEqual(calls, ["What is the website on the Contact Us page and the phone number?"]);
    });
});
