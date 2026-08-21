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
