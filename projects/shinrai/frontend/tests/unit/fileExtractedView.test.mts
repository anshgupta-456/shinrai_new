/**
 * fileExtractedView.test.mts — Extracted tab for images / OCR files.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { fileHasExtractedView } from "../../src/lib/fileExtractedView.ts";

test("an image with a blob shows the Extracted tab even with no chunks_indexed", () => {
    assert.equal(
        fileHasExtractedView({
            name: "scan.jpg",
            meta: JSON.stringify({ blob_ext: ".jpg" }),
        }),
        true,
    );
});

test("an image with stored OCR text shows the Extracted tab", () => {
    assert.equal(
        fileHasExtractedView({
            name: "scan.png",
            meta: JSON.stringify({ blob_ext: ".png", extracted_text: "Name: Asha" }),
        }),
        true,
    );
});

test("chunks_indexed as a string still counts", () => {
    assert.equal(
        fileHasExtractedView({
            name: "notes.pdf",
            meta: JSON.stringify({ blob_ext: ".pdf", chunks_indexed: "3" }),
        }),
        true,
    );
});

test("a grade record without a blob does not get an Extracted tab", () => {
    assert.equal(
        fileHasExtractedView({
            name: "grade:sub-1",
            meta: JSON.stringify({ feedback: "# good", submission_id: "sub-1" }),
        }),
        false,
    );
});
