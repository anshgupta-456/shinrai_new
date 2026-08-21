import { test } from "node:test";
import assert from "node:assert/strict";
import {
    enrichedChunksAreSafeToReplace,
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
    assert.equal(enrichedChunksAreSafeToReplace(96, 3), false);
    assert.equal(enrichedChunksAreSafeToReplace(96, 90), true);
    assert.equal(enrichedChunksAreSafeToReplace(1, 6), true);
    assert.equal(enrichedChunksAreSafeToReplace(0, 3), true);
    assert.equal(enrichedChunksAreSafeToReplace(10, 3), false);
});
