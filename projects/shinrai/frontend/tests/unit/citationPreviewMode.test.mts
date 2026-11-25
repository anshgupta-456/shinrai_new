/**
 * citationPreviewMode.test.mts — what the citation preview shows under a source's excerpt.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found 2026-11-07: an old chat cites a file that was deleted since; Core answers 404 for its original, and the preview said
 * "Preview available for PDF originals only" — as if the file were there in the wrong format. A missing original now says so.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { citationPreviewMode } from "../../src/lib/citations/previewMode.ts";

test("no original (deleted since the answer, or not stored) is 'missing', not 'PDF only'", () => {
    assert.equal(citationPreviewMode(null), "missing");
    assert.equal(citationPreviewMode(null, "e2e-test-116-Re-Amazing-Kitten.docx"), "missing");
});

test("a PDF is shown as pages, by its type or its first bytes", () => {
    assert.equal(citationPreviewMode({ type: "application/pdf", pdfMagic: false }), "pdf");
    assert.equal(citationPreviewMode({ type: "application/octet-stream", pdfMagic: true }), "pdf");
});

test("text originals are shown as text, by type or by name", () => {
    assert.equal(citationPreviewMode({ type: "text/plain; charset=utf-8", pdfMagic: false }), "text");
    for (const name of ["notes.md", "a.TXT", "rows.csv", "x.json", "run.log"]) {
        assert.equal(citationPreviewMode({ type: "application/octet-stream", pdfMagic: false }, name), "text", name);
    }
});

test("an original that is neither (a .docx) cannot be previewed here", () => {
    const docx = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
    assert.equal(citationPreviewMode({ type: docx, pdfMagic: false }, "Re-Cancun.docx"), "unavailable");
});
