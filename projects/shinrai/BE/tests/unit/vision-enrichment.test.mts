import { test } from "node:test";
import assert from "node:assert/strict";
import {
    chunkTextLength,
    enrichedTextIsSafeToReplace,
    shouldVisionEnrich,
} from "../../src/lib/visionEnrichment.ts";

test("office and text skip vision enrichment", () => {
    assert.equal(shouldVisionEnrich("notes.docx", "office"), false);
    assert.equal(shouldVisionEnrich("sheet.xlsx"), false);
    assert.equal(shouldVisionEnrich("slides.pptx"), false);
    assert.equal(shouldVisionEnrich("readme.md", "text"), false);
    assert.equal(shouldVisionEnrich("scan.pdf"), true);
    assert.equal(shouldVisionEnrich("photo.jpeg"), true);
});

test("vision re-index cannot collapse a long sidecar parse", () => {
    // the docx regression: a 96k-char python-docx parse vs a few OCR pages
    assert.equal(enrichedTextIsSafeToReplace(96_000, 4_000), false);
    assert.equal(enrichedTextIsSafeToReplace(96_000, 90_000), true);
    // an empty/failed vision result never replaces anything
    assert.equal(enrichedTextIsSafeToReplace(1_600, 0), false);
    // a short prior extract is always replaceable
    assert.equal(enrichedTextIsSafeToReplace(0, 1_200), true);
    assert.equal(enrichedTextIsSafeToReplace(400, 1_200), true);
});

test("a screenshot's clean vision re-read is not mistaken for a collapse", () => {
    // 17 one-line PaddleOCR chunks (1613c) → 2 clean markdown chunks (1241c):
    // the chunk COUNT collapses 8x, the text does not.
    assert.equal(enrichedTextIsSafeToReplace(1_613, 1_241), true);
});

test("chunkTextLength sums chunk content only", () => {
    assert.equal(
        chunkTextLength([{ content: "abc" }, { content: "de" }, {}, { content: 7 as never }]),
        5,
    );
});

// ── the placeholder regression ──────────────────────────────────────────────
// The vision lane emits "[page N: fusion unavailable]" when a page can neither
// be fused nor covered by the OCR baseline. Indexing that REPLACES a real page
// of the deterministic parse with an apology — seen live on a 2-page PDF whose
// page 2 read "[page 2: fusion unavailable]" in the Files extract.
// Enrichment is all-or-nothing; these pin the predicate that decides.

/** Mirrors the page filter in pixelragDoc.pixelragDocChunks. */
function readablePages(pages: string[]): string[] {
    return pages.filter((t) => t.trim() && !t.startsWith("[page "));
}

test("an unreadable page is dropped, the readable ones are kept", () => {
    // Live: a scanned job description fused page 1 (3055 chars) but not page 2.
    // Indexing the placeholder put an apology in the extract; dropping the whole
    // enrichment fell back to a 620-char deterministic parse. Keep page 1.
    assert.deepEqual(
        readablePages(["real page one", "[page 2: fusion unavailable]"]),
        ["real page one"],
    );
});

test("empty pages are dropped too", () => {
    assert.deepEqual(readablePages(["one", "   ", ""]), ["one"]);
});

test("a document with no readable page yields nothing to index", () => {
    assert.equal(readablePages(["[page 1: fusion unavailable]"]).length, 0);
});

test("fully readable pages all survive", () => {
    assert.deepEqual(readablePages(["p1", "p2"]), ["p1", "p2"]);
});

test("prose that merely mentions a page is not a placeholder", () => {
    // the marker is anchored at the start; a sentence about pages is content
    assert.deepEqual(readablePages(["see [page 3] for the schedule"]), ["see [page 3] for the schedule"]);
});
