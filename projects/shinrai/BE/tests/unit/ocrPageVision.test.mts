/**
 * ocrPageVision.test.mts — pick OCR/scan pages for query-time genius vision.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Pure: no network, no blobs. Full retrieved files when pageCounts is set;
 * otherwise every unique hit page (no 2-page default). Skips born-digital
 * text, and prefers citation order so [1] is attached before [8].
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { selectOcrPageRefs, fitVisionImages } from "../../src/lib/ocrPageVision.ts";

function hit(over: Record<string, unknown> = {}) {
    return {
        document_id: "file_aaa",
        page_start: 1,
        source_kind: "ocr",
        ref: 1,
        ...over,
    };
}

test("selectOcrPageRefs keeps OCR hits in citation order and caps only when maxPages is set", () => {
    const hits = [
        hit({ document_id: "a", page_start: 1, ref: 1 }),
        hit({ document_id: "b", page_start: 1, ref: 2 }),
        hit({ document_id: "c", page_start: 2, ref: 3 }),
    ];
    const capped = selectOcrPageRefs(hits, { maxPages: 2 });
    assert.deepEqual(capped, [
        { document_id: "a", page: 1, ref: 1 },
        { document_id: "b", page: 1, ref: 2 },
    ]);
    const all = selectOcrPageRefs(hits, { maxPages: 0 });
    assert.equal(all.length, 3);
    assert.equal(all[2].document_id, "c");
});

test("selectOcrPageRefs expands every page of each retrieved file", () => {
    const refs = selectOcrPageRefs(
        [
            hit({ document_id: "a", page_start: 3, ref: 1 }),
            hit({ document_id: "b", page_start: 1, ref: 2 }),
        ],
        { maxPages: 0, pageCounts: { a: 4, b: 2 } },
    );
    assert.deepEqual(
        refs.map((r) => `${r.document_id}#${r.page}`),
        ["a#1", "a#2", "a#3", "a#4", "b#1", "b#2"],
    );
});

test("selectOcrPageRefs dedupes the same document page", () => {
    const refs = selectOcrPageRefs([
        hit({ document_id: "a", page_start: 1, ref: 1 }),
        hit({ document_id: "a", page_start: 1, ref: 3 }),
        hit({ document_id: "a", page_start: 2, ref: 4 }),
    ]);
    assert.deepEqual(refs, [
        { document_id: "a", page: 1, ref: 1 },
        { document_id: "a", page: 2, ref: 4 },
    ]);
});

test("selectOcrPageRefs skips born-digital text / pdf without ocr_used", () => {
    const refs = selectOcrPageRefs([
        hit({ document_id: "txt", source_kind: "text", ref: 1 }),
        hit({ document_id: "pdf", source_kind: "pdf", ocr_used: false, ref: 2 }),
        hit({ document_id: "scan", source_kind: "ocr", ref: 3 }),
    ]);
    assert.deepEqual(refs, [{ document_id: "scan", page: 1, ref: 3 }]);
});

test("selectOcrPageRefs includes image kinds and pdf when ocr_used", () => {
    const refs = selectOcrPageRefs([
        hit({ document_id: "jpg", source_kind: "image", ref: 1 }),
        hit({ document_id: "scanpdf", source_kind: "pdf", ocr_used: true, ref: 2 }),
    ]);
    assert.equal(refs.length, 2);
    assert.equal(refs[0].document_id, "jpg");
    assert.equal(refs[1].document_id, "scanpdf");
});

test("selectOcrPageRefs includes pdf_ocr / image_ocr ingest kinds", () => {
    const refs = selectOcrPageRefs([
        hit({ document_id: "p", source_kind: "pdf_ocr", ref: 1 }),
        hit({ document_id: "i", source_kind: "image_ocr", ref: 2 }),
    ]);
    assert.equal(refs.length, 2);
});

test("selectOcrPageRefs treats GBrain default text + ocr_used as a scan", () => {
    const refs = selectOcrPageRefs([
        hit({ document_id: "legacy", source_kind: "text", ocr_used: true, ref: 1 }),
    ]);
    assert.deepEqual(refs, [{ document_id: "legacy", page: 1, ref: 1 }]);
});

test("selectOcrPageRefs treats missing source_kind as ineligible (no silent PDF vision)", () => {
    const refs = selectOcrPageRefs([
        hit({ document_id: "unknown", source_kind: undefined, ref: 1 }),
    ]);
    assert.deepEqual(refs, []);
});

test("fitVisionImages drops decoded payloads over the Hermes body budget", () => {
    const tiny = Buffer.from("jpeg-ok").toString("base64");
    const huge = Buffer.alloc(400_001, 7).toString("base64");
    const kept = fitVisionImages([
        { document_id: "a", page: 1, ref: 1, mime: "image/jpeg", b64: tiny },
        { document_id: "b", page: 1, ref: 2, mime: "image/jpeg", b64: huge },
    ]);
    assert.equal(kept.length, 1);
    assert.equal(kept[0].document_id, "a");
});

test("fitVisionImages stops when the total decoded budget is exhausted", () => {
    const chunk = Buffer.alloc(40, 3).toString("base64");
    const pages = [1, 2, 3, 4].map((page) => ({
        document_id: "a",
        page,
        ref: 1,
        mime: "image/jpeg" as const,
        b64: chunk,
    }));
    const kept = fitVisionImages(pages, 90);
    assert.equal(kept.length, 2);
    assert.deepEqual(
        kept.map((p) => p.page),
        [1, 2],
    );
});
