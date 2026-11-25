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
import {
    selectOcrPageRefs,
    selectRetrievedScanPages,
    fitVisionImages,
    pageVisionInstruction,
} from "../../src/lib/ocrPageVision.ts";

const img = (scope?: "full" | "retrieved") => ({ document_id: "d", page: 1, ref: 1, mime: "image/jpeg", b64: "AAA", ...(scope ? { scope } : {}) });

test("pageVisionInstruction: retrieved pages are never described as whole files", () => {
    // The fax answer went wrong on exactly this: one page shown, "these are the FULL SOURCE FILES" said, so the
    // model concluded the order details were not in the file at all.
    const text = pageVisionInstruction([img("retrieved")]);
    assert.doesNotMatch(text, /FULL SOURCE FILES/);
    assert.match(text, /not whole files/i);
    assert.match(text, /\[n\]/);
});

test("pageVisionInstruction: a pinned document's every page is still its full file", () => {
    assert.match(pageVisionInstruction([img("full")]), /FULL SOURCE FILES/);
    assert.match(pageVisionInstruction([img()]), /FULL SOURCE FILES/, "no scope means the old full-file behaviour");
    assert.equal(pageVisionInstruction([]), "");
});

// Measured 2026-10-06 on the Assistant: attaching EVERY page of EVERY scan among the hits sent 25 page images of an
// unrelated brochure (hit ranks 4-6) with a question whose answer sat in hit [1]'s text, and the 9B genius answered
// about the brochure. A retrieval turn now shows only the retrieved pages of scans ranked among the top hits.
const scan = (document_id: string, page_start: number, ref: number) => ({ document_id, page_start, ref, source_kind: "image_ocr" });
const text = (document_id: string, ref: number) => ({ document_id, page_start: 1, ref, source_kind: "text" });

test("selectRetrievedScanPages: a scan ranked below the top hits gets no pages", () => {
    const hits = [text("pptx", 1), text("email", 2), text("paper", 3), scan("brochure", 17, 4), scan("brochure", 5, 5), scan("brochure", 9, 6)];
    assert.deepEqual(selectRetrievedScanPages(hits), []);
});

test("selectRetrievedScanPages: a top-ranked scan shows the pages retrieval found, in rank order, once each", () => {
    // the fax: its answer is on page 2, its cover on page 1
    const hits = [scan("fax", 2, 1), scan("fax", 2, 2), scan("fax", 1, 3), text("po", 4)];
    assert.deepEqual(selectRetrievedScanPages(hits), [
        { document_id: "fax", page: 2, ref: 1 },
        { document_id: "fax", page: 1, ref: 3 },
    ]);
});

test("selectRetrievedScanPages: every retrieved page of a top-ranked scan counts, a low-ranked scan's none", () => {
    const hits = [scan("A", 1, 1), text("t", 2), text("u", 3), text("v", 4), scan("A", 4, 5), scan("C", 1, 6)];
    assert.deepEqual(
        selectRetrievedScanPages(hits).map((p) => `${p.document_id}#${p.page}`),
        ["A#1", "A#4"],
    );
});

test("selectRetrievedScanPages: the search rank orders the pages when the citations are not numbered by rank", () => {
    // A short top document is grounded whole (brainClient.ts): its parts are [1]–[k] in reading order, so citation
    // number and rank differ. The page that ranked best comes first; a scan ranked second keeps its pages; the
    // labels keep the citation numbers the model sees.
    const hits = [
        { ...scan("A", 5, 3), rank: 1 },
        { ...scan("B", 2, 6), rank: 2 },
        { ...scan("A", 1, 1), rank: 3 },
    ];
    assert.deepEqual(selectRetrievedScanPages(hits, { cap: 2 }), [
        { document_id: "A", page: 5, ref: 3 },
        { document_id: "B", page: 2, ref: 6 },
    ]);
});

test("selectRetrievedScanPages: the page cap holds", () => {
    const hits = [scan("A", 1, 1), scan("A", 2, 2), scan("B", 1, 3), scan("A", 3, 4)];
    assert.equal(selectRetrievedScanPages(hits, { cap: 3 }).length, 3);
    assert.equal(selectRetrievedScanPages(hits, { topRefs: 1 }).length, 3, "only A, ranked first: pages 1, 2, 3");
});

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
