import { test } from "node:test";
import assert from "node:assert/strict";
import { parseFileQuality, qualityChip } from "../../src/lib/fileQuality.ts";

test("missing quality is a no-op", () => {
    assert.equal(parseFileQuality("{}"), null);
    assert.equal(parseFileQuality({ ocr_used: true }), null);
    assert.equal(qualityChip(null, false), null);
});

test("clean born-digital quality does not render a chip", () => {
    const q = parseFileQuality({
        quality: { ocr_used: false, warnings: [], tables_detected: 1, tables_with_structure: 1 },
    });
    assert.equal(q, null);
});

test("ocr_used without degrade yields an OCR chip", () => {
    const q = parseFileQuality({
        quality: { ocr_used: true, warnings: ["ocr_used"], mean_confidence: 0.92 },
    });
    assert.deepEqual(q, {
        ocr_used: true,
        degraded: false,
        warnings: ["ocr_used"],
        mean_confidence: 0.92,
    });
    assert.deepEqual(qualityChip(q, false), { kind: "ocr", label: "OCR" });
    assert.deepEqual(qualityChip(q, true), { kind: "ocr", label: "OCR" });
});

test("low confidence or sparse pages yield a degraded chip", () => {
    const q = parseFileQuality(
        JSON.stringify({
            quality: { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], mean_confidence: 0.41 },
        }),
    );
    assert.equal(q?.degraded, true);
    assert.equal(qualityChip(q, false)?.kind, "degraded");
    assert.equal(qualityChip(q, true)?.label, "OCR信頼度低");
});

test("sparse pages without OCR use the extraction-quality chip", () => {
    const q = parseFileQuality({
        quality: { ocr_used: false, warnings: ["sparse_pages"], empty_pages: [2] },
    });
    assert.equal(q?.degraded, true);
    assert.equal(qualityChip(q, false)?.label, "Low extraction quality");
    assert.equal(qualityChip(q, true)?.label, "抽出品質低");
});
