/**
 * extractedText.test.mts — persist OCR/sidecar text even when GBrain did not index.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import {
    extractedTextFromChunks,
    extractedTextFromMeta,
} from "../../src/lib/extractedText.ts";

test("joins sidecar text/content chunks and drops empties", () => {
    assert.equal(
        extractedTextFromChunks([
            { text: "Name: Asha" },
            { content: "Q1 photosynthesis" },
            { text: "   " },
            { text: "[Non-Text]" },
        ]),
        "Name: Asha\n\nQ1 photosynthesis",
    );
});

test("extractedTextFromMeta reads stored extracted_text", () => {
    assert.equal(extractedTextFromMeta({ extracted_text: "  hello  " }), "hello");
    assert.equal(extractedTextFromMeta(JSON.stringify({ extracted_text: "sheet" })), "sheet");
    assert.equal(extractedTextFromMeta("{}"), "");
});
