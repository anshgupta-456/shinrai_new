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
import { citeText, excerptCue, groundInBrain, identityLabel } from "../../src/lib/brainClient.ts";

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
        assert.match(out.contextBlock, /\[1\] Doc \(p\.1\) › 規程 › 第1条 目的 ‹chunk · rank 1\/1›\n本文です。/);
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
        assert.match(out.contextBlock, /\[1\] Doc \(p\.1\) ‹chunk · rank 1\/1›\n本文です。/);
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

test("default request body carries no Stage-6 keys (top_k=8, ns, and the whole-document budget only)", async () => {
    // whole_document_chars is the one default addition (2026-11-06, wholeDocumentGrounding.test.mts); a GBrain
    // without the knob ignores it.
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({ results: [] });
    try {
        await groundInBrain("t", "corporate", "q");
        const body = JSON.parse(String(fx.calls[0].init.body));
        assert.deepEqual(Object.keys(body).sort(), ["product", "query", "tenant_id", "top_k", "whole_document_chars"]);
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

test("identity card replaces the filename on the excerpt line", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({
        results: [row({
            title: "text_report_064.txt",
            page_start: 7,
            page_end: 7,
            section_path: "Cash Flow Statement",
            content: "Cash from operations 340.1",
            primary_content: "Cash from operations 340.1",
            identity: {
                issuer: "VanArsdel Ltd.",
                title_text: "Investor Relations Pack",
                period: { fy: 2023, quarter: "Q2" },
            },
        })],
    });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.match(
            out.contextBlock,
            /\[1\] VanArsdel Ltd\. — Investor Relations Pack, FY2023 Q2 \(p\.7\) › Cash Flow Statement ‹chunk · rank 1\/1›\nCash from operations 340\.1/,
        );
        assert.ok(!out.contextBlock.includes("text_report_064"));
        assert.equal(out.citations[0].quote, "Cash from operations 340.1");
        assert.equal(out.citations[0].title, "text_report_064.txt");
    } finally {
        teardown(fx);
    }
});

test("W6.1 identity-rich excerpt is one line: identity, section, compact cue", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({
        results: [row({
            title: "text_report_064.txt",
            page_start: 7,
            page_end: 7,
            section_path: "Cash Flow Statement",
            content: "Cash from Operations     340.1",
            primary_content: "Cash from Operations     340.1",
            identity: {
                issuer: "VanArsdel Ltd.",
                title_text: "Investor Relations Pack",
                period: { fy: 2023, quarter: "Q2" },
            },
            meta: { block_type: "table_row", numbers: ["340.1"] },
        })],
    });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.match(
            out.contextBlock,
            /\[1\] VanArsdel Ltd\. — Investor Relations Pack, FY2023 Q2 \(p\.7\) › Cash Flow Statement ‹table · rank 1\/1 · has figures›\nCash from Operations     340\.1/,
        );
        assert.ok(!out.contextBlock.includes("\n‹"), "cue stays on the excerpt header, not a following line");
        assert.equal(out.citations[0].quote, "Cash from Operations     340.1");
        assert.ok(!("meta" in out.citations[0]));
    } finally {
        teardown(fx);
    }
});

test("citeText prefers primary_content over the overlap-padded content", () => {
    assert.equal(
        citeText({
            content: "previous tail\n\nown span",
            primary_content: "own span",
            char_start: 0,
            char_end: 8,
        }),
        "own span",
    );
});

test("identityLabel falls back to the filename when the card is empty", () => {
    assert.equal(identityLabel(null, "scan.pdf"), "scan.pdf");
    assert.equal(identityLabel({ issuer: "北風工業" }, "scan.pdf"), "北風工業");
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

test("excerptCue names block type, rank, figures, and low-confidence OCR", () => {
    assert.equal(
        excerptCue({ meta: { block_type: "table_row", numbers: ["340.1"] } }, 1, 8),
        "‹table · rank 1/8 · has figures›",
    );
    assert.equal(
        excerptCue({ meta: { block_type: "prose", ocr_confidence: 0.4 } }, 2, 8),
        "‹prose · rank 2/8 · low-confidence OCR›",
    );
    assert.equal(excerptCue({ meta: null }, 1, 1), "‹chunk · rank 1/1›");
});

// Measured 2026-10-12: printed pages OCR read score 0.957–0.971, a handwritten deck 0.755–0.806 ("Heuard" for "Reward"). The
// ingest sidecar now stamps each chunk with its page's score; the cue must fire for the handwriting and stay quiet for print.
test("excerptCue marks handwriting-grade OCR (0.76–0.81) and stays quiet for printed-grade OCR (0.96)", () => {
    assert.equal(excerptCue({ meta: { block_type: "prose", ocr_confidence: 0.78 } }, 1, 4), "‹prose · rank 1/4 · low-confidence OCR›");
    assert.equal(excerptCue({ meta: { block_type: "prose", ocr_confidence: 0.806 } }, 1, 4), "‹prose · rank 1/4 · low-confidence OCR›");
    assert.equal(excerptCue({ meta: { block_type: "prose", ocr_confidence: 0.96 } }, 1, 4), "‹prose · rank 1/4›");
    assert.equal(excerptCue({ meta: { block_type: "prose", ocr_confidence: 0.85 } }, 1, 4), "‹prose · rank 1/4›", "exactly at the line is not weak");
});

test("table-row excerpt line carries cue; cited quote stays the raw row", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({
        results: [row({
            content: "Cash from Operations     340.1",
            primary_content: "Cash from Operations     340.1",
            section_path: "Cash Flow Statement",
            meta: {
                block_type: "table_row",
                numbers: ["340.1"],
                ocr_confidence: 0.4,
            },
        }), row({
            chunk_id: "c2",
            content: "Cover page.",
            page_start: 1,
            page_end: 1,
            meta: { block_type: "prose", position_ratio: 0 },
        })],
    });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.match(
            out.contextBlock,
            /\[1\] Doc \(p\.1\) › Cash Flow Statement ‹table · rank 1\/2 · has figures · low-confidence OCR›\nCash from Operations     340\.1/,
        );
        assert.match(out.contextBlock, /\[2\] Doc \(p\.1\) ‹prose · rank 2\/2›\nCover page\./);
        assert.equal(out.citations[0].quote, "Cash from Operations     340.1");
        assert.ok(out.numbersByRef, "a grounded answer must carry the per-ref numbers");
    assert.deepEqual(out.numbersByRef[1], ["340.1"]);
        assert.ok(!("meta" in out.citations[0]));
    } finally {
        teardown(fx);
    }
});

test("answer contract tells the model to lead with the value and not mix issuers", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({ results: [row()] });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.match(out.contextBlock, /Excerpts are ranked: \[1\] is the strongest match/);
        assert.match(out.contextBlock, /single value, answer with that value first/);
        assert.match(out.contextBlock, /Copy distinctive modifiers/);
        assert.match(out.contextBlock, /even when it is not \[1\]/);
        assert.match(out.contextBlock, /Do not open with a table/);
        assert.match(out.contextBlock, /document identity best matches the question/);
        assert.match(out.contextBlock, /different organization or period/);
        assert.match(out.contextBlock, /low-confidence OCR/);
        assert.match(out.contextBlock, /Do not invent/);
    } finally {
        teardown(fx);
    }
});

test("table neighbours ride a sidecar fence; cited quote stays the hit row", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({
        results: [row({
            content: "Cash from Operations     340.1",
            primary_content: "Cash from Operations     340.1",
            section_path: "Cash Flow Statement",
            meta: { block_type: "table_row", table_id: 0, row_index: 1, numbers: ["340.1"] },
        })],
        table_neighbours: [{
            document_id: "d1",
            table_id: 0,
            section_path: "Cash Flow Statement",
            hit_refs: [1],
            truncated: false,
            rows: [
                { row_index: 0, content: "Cash from investing     12.0", hit: false },
                { row_index: 1, content: "Cash from Operations     340.1", hit: true },
                { row_index: 2, content: "Net change in cash      348.0", hit: false },
            ],
        }],
    });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.match(out.contextBlock, /SHINRAI_TABLE_CONTEXT — UNTRUSTED DATA/);
        assert.match(out.contextBlock, /Cash from investing     12\.0/);
        assert.match(out.contextBlock, /\[1\] Cash from Operations     340\.1/);
        assert.match(out.contextBlock, /Net change in cash      348\.0/);
        assert.equal(out.citations[0].quote, "Cash from Operations     340.1");
        assert.equal(out.citations.length, 1);
        assert.ok(!("table_neighbours" in out.citations[0]));
        assert.ok(
            out.contextBlock.indexOf("SHINRAI_RETRIEVED_SOURCES") <
                out.contextBlock.indexOf("SHINRAI_TABLE_CONTEXT"),
        );
    } finally {
        teardown(fx);
    }
});

test("no table-context block when GBrain omits the sidecar", async () => {
    process.env[BRAIN] = "http://brain:8210";
    const fx = installFetch({ results: [row()] });
    try {
        const out = await groundInBrain("t", "corporate", "q");
        assert.ok(out);
        assert.ok(!out.contextBlock.includes("SHINRAI_TABLE_CONTEXT"));
    } finally {
        teardown(fx);
    }
});
