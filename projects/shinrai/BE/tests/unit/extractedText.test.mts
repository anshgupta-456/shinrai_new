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

test("a table's row chunks are retrieval aids, not extra text: the table is shown once", () => {
    // The sidecar emits the table (parent) AND one child per row so the Brain can find a single row. Both are in `chunks`;
    // the Extracted tab used to concatenate both, so every spreadsheet/table row was shown twice.
    const table = "# Prices\nItem\tUnit price\nQuasar-9 pump\t4250\nSeal kit\t980";
    const out = extractedTextFromChunks([
        { text: "Intro paragraph", meta: { block_type: "prose" } },
        { text: table, meta: { block_type: "table", table_id: 0 } },
        { text: "Quasar-9 pump\t4250", meta: { block_type: "table_row", table_id: 0, row_index: 0 } },
        { text: "Seal kit\t980", meta: { block_type: "table_row", table_id: 0, row_index: 1 } },
        { text: "Closing paragraph" },
    ]);
    assert.equal(out, `Intro paragraph\n\n${table}\n\nClosing paragraph`);
    assert.equal(out.split("Seal kit").length - 1, 1, "each row appears once");
});

test("row chunks are not dropped when there is no parent table to show them", () => {
    // Defensive: if only row chunks arrive (a parent that failed to parse), their text is the only copy — keep it.
    const out = extractedTextFromChunks([
        { text: "Quasar-9 pump\t4250", meta: { block_type: "table_row", table_id: 0, row_index: 0 } },
        { text: "Seal kit\t980", meta: { block_type: "table_row", table_id: 0, row_index: 1 } },
    ]);
    assert.equal(out, "Quasar-9 pump\t4250\n\nSeal kit\t980");
});

test("a row child of ANOTHER table is kept when its own table is missing", () => {
    const out = extractedTextFromChunks([
        { text: "T0 head\nA\t1", meta: { block_type: "table", table_id: 0 } },
        { text: "A\t1", meta: { block_type: "table_row", table_id: 0, row_index: 0 } },
        { text: "B\t2", meta: { block_type: "table_row", table_id: 1, row_index: 0 } },
    ]);
    assert.equal(out, "T0 head\nA\t1\n\nB\t2");
});

test("extractedTextFromMeta reads stored extracted_text", () => {
    assert.equal(extractedTextFromMeta({ extracted_text: "  hello  " }), "hello");
    assert.equal(extractedTextFromMeta(JSON.stringify({ extracted_text: "sheet" })), "sheet");
    assert.equal(extractedTextFromMeta("{}"), "");
});
