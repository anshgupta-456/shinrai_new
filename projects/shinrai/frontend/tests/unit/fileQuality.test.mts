import { test } from "node:test";
import assert from "node:assert/strict";
import { canReread, failedChip, isBeingRead, parseFileQuality, qualityChip } from "../../src/lib/fileQuality.ts";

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
        empty_pages: [],
        low_pages: [],
        low_page_count: 0,
        vision_pages: [],
        low_covered: false,
        ocr_unavailable: false,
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
    assert.equal(qualityChip(q, true)?.label, "OCR信頼度低 — 誤りを含む可能性があります");
});

test("sparse pages name the pages, they are not a 'low-confidence' reading", () => {
    const q = parseFileQuality({
        quality: { ocr_used: false, warnings: ["sparse_pages"], empty_pages: [2] },
    });
    assert.equal(q?.degraded, true);
    assert.equal(qualityChip(q, false)?.label, "Page 2 could not be read");
    assert.equal(qualityChip(q, true)?.label, "読み取れなかったページ: 2");
});

test("the brochure case: OCR ran, pages 11 and 12 came back empty — the chip says which pages, not 'low-confidence OCR'", () => {
    const q = parseFileQuality({
        quality: { ocr_used: true, warnings: ["ocr_used", "sparse_pages"], empty_pages: [11, 12], low_confidence_pages: [] },
    });
    assert.deepEqual(qualityChip(q, false), { kind: "degraded", label: "Pages 11, 12 could not be read" });
    assert.equal(qualityChip(q, true)?.label, "読み取れなかったページ: 11, 12");
});

test("a long list of pages is cut, not run on", () => {
    const q = parseFileQuality({ quality: { ocr_used: true, warnings: ["sparse_pages"], empty_pages: [3, 4, 5, 6, 7, 8, 9, 10] } });
    assert.equal(qualityChip(q, false)?.label, "Pages 3, 4, 5, 6, 7, 8 … could not be read");
});

test("sparse pages without a page list fall back to the general label", () => {
    const q = parseFileQuality({ quality: { ocr_used: false, warnings: ["sparse_pages"] } });
    assert.equal(qualityChip(q, false)?.label, "Low extraction quality");
    assert.equal(qualityChip(q, true)?.label, "抽出品質低");
});

test("low OCR confidence is still reported as low confidence, even next to sparse pages", () => {
    const q = parseFileQuality({
        quality: { ocr_used: true, warnings: ["low_ocr_confidence", "sparse_pages"], empty_pages: [4], mean_confidence: 0.4 },
    });
    assert.equal(qualityChip(q, false)?.label, "Low-confidence OCR — the text may contain errors");
});

test("a document read while OCR was offline says so, and that it will be read again", () => {
    const q = parseFileQuality({
        quality: { ocr_used: false, warnings: ["sparse_pages", "ocr_unavailable"], empty_pages: [2], ocr_unavailable: true },
    });
    assert.equal(q?.ocr_unavailable, true);
    assert.equal(qualityChip(q, false)?.label, "OCR was offline — image pages will be read again automatically");
    assert.match(qualityChip(q, true)?.label ?? "", /OCR停止中/);
    // the warning alone is enough (an older card without the field)
    assert.equal(parseFileQuality({ quality: { warnings: ["ocr_unavailable"] } })?.ocr_unavailable, true);
});

test("junk in the page list is ignored", () => {
    const q = parseFileQuality({ quality: { warnings: ["sparse_pages"], empty_pages: [0, -1, 2.5, "3", null, 7] } });
    assert.deepEqual(q?.empty_pages, [7]);
});

test("Read again is offered for a poorly extracted document whose original is stored", () => {
    const poor = { status: "done", blob_ext: ".pdf", quality: { ocr_used: true, warnings: ["ocr_used", "sparse_pages"], empty_pages: [11, 12] } };
    assert.equal(canReread(poor), true);
    assert.equal(canReread(JSON.stringify(poor)), true, "the row's meta arrives as a string");
    assert.equal(canReread({ ...poor, quality: { ocr_used: true, warnings: ["ocr_unavailable"], ocr_unavailable: true } }), true);
    assert.equal(canReread({ ...poor, quality: { ocr_used: true, warnings: ["low_ocr_confidence", "sparse_pages"], empty_pages: [3], mean_confidence: 0.3 } }), true, "weak AND missing pages");
});

test("no Read again for a clean document, an OCR-only chip, no stored original, or a job in progress", () => {
    const base = { status: "done", blob_ext: ".pdf" };
    assert.equal(canReread({ ...base, quality: { ocr_used: false, warnings: [] } }), false, "clean");
    assert.equal(canReread({ ...base, quality: { ocr_used: true, warnings: ["ocr_used"], mean_confidence: 0.95 } }), false, "OCR worked");
    assert.equal(canReread({ ...base, blob_ext: undefined, quality: { warnings: ["sparse_pages"], empty_pages: [2] } }), false, "no original");
    assert.equal(canReread({ ...base, blob_ext: "", quality: { warnings: ["sparse_pages"], empty_pages: [2] } }), false, "empty ext");
    for (const status of ["processing", "parsing", "embedding", "transcribing"]) {
        assert.equal(canReread({ ...base, status, quality: { warnings: ["sparse_pages"], empty_pages: [2] } }), false, status);
        assert.equal(isBeingRead({ status }), true);
    }
    assert.equal(isBeingRead({ status: "done" }), false);
    assert.equal(canReread({}), false);
});

test("a document that failed to read, with its original kept, can be read again (a 22 MB deck refused at the size cap)", () => {
    const failed = { status: "failed", blob_ext: ".pdf", reason: "ingest 413: file exceeds the 20MB upload cap" };
    assert.equal(canReread(failed), true);
    assert.equal(canReread(JSON.stringify(failed)), true, "the row's meta arrives as a string");
    assert.equal(canReread({ ...failed, blob_ext: undefined }), false, "no original to read from");
    assert.equal(canReread({ ...failed, blob_ext: "" }), false);
    assert.equal(canReread({ status: "failed" }), false);
});

test("a failed document says it could not be read; a size refusal says why, in the UI language", () => {
    const tooLarge = { status: "failed", blob_ext: ".pdf", reason: "ingest 413: file exceeds the 20MB upload cap" };
    assert.deepEqual(failedChip(tooLarge, false), { kind: "degraded", label: "Could not be read — larger than the upload limit" });
    assert.deepEqual(failedChip(tooLarge, true), { kind: "degraded", label: "読み取れませんでした（アップロード上限超過）" });
    assert.deepEqual(failedChip({ status: "failed", reason: "ingest 422: corrupt pdf" }, false), { kind: "degraded", label: "Could not be read" });
    assert.deepEqual(failedChip(JSON.stringify({ status: "failed" }), true), { kind: "degraded", label: "読み取れませんでした" });
});

test("a file type the server cannot read says so and how to fix it, and is not offered Read again (it cannot succeed)", () => {
    // The sidecar answers 415 when the host has no converter (legacy .doc/.ppt/.xls need LibreOffice) or the format is unsupported.
    const legacy = {
        status: "failed",
        blob_ext: ".doc",
        reason: "ingest 415: a .doc file needs LibreOffice to be read, and it is not installed on this server — save the file as .docx / .pptx / .xlsx (or PDF) and upload it again",
    };
    assert.deepEqual(failedChip(legacy, false), {
        kind: "degraded",
        label: "This file type can't be read here — save it as .docx, .pptx, .xlsx or PDF and upload it again",
    });
    assert.deepEqual(failedChip(legacy, true), {
        kind: "degraded",
        label: "このファイル形式は読み取れません — .docx / .pptx / .xlsx / PDF として保存し、もう一度アップロードしてください",
    });
    assert.equal(canReread(legacy), false, "the same file would fail the same way");
    assert.equal(canReread(JSON.stringify(legacy)), false);
    // any other failure keeps its Read again (a transient parser fault, an OCR outage, a raised size cap)
    assert.equal(canReread({ status: "failed", blob_ext: ".pdf", reason: "ingest 500: internal ingest error" }), true);
    assert.equal(canReread({ status: "failed", blob_ext: ".pdf", reason: "ingest 413: file exceeds the 20MB upload cap" }), true);
});

test("only a failed document gets a failed chip", () => {
    assert.equal(failedChip({ status: "done" }, false), null);
    assert.equal(failedChip({ status: "processing" }, false), null);
    assert.equal(failedChip({}, false), null);
});

test("handwriting-grade OCR is degraded even without a warning list (measured 0.76-0.81; printed 0.96-0.97)", () => {
    const hand = parseFileQuality({ quality: { ocr_used: true, warnings: ["ocr_used"], mean_confidence: 0.78 } });
    assert.equal(hand?.degraded, true);
    assert.equal(qualityChip(hand, false)?.label, "Low-confidence OCR — the text may contain errors");
    const printed = parseFileQuality({ quality: { ocr_used: true, warnings: ["ocr_used"], mean_confidence: 0.96 } });
    assert.equal(printed?.degraded, false);
    assert.deepEqual(qualityChip(printed, false), { kind: "ocr", label: "OCR" });
    const edge = parseFileQuality({ quality: { ocr_used: true, warnings: ["ocr_used"], mean_confidence: 0.85 } });
    assert.equal(edge?.degraded, false, "exactly at the line is not weak");
});

test("a low-confidence reading is not offered Read again: the same pixels would give the same text", () => {
    const hand = { status: "done", blob_ext: ".pdf", quality: { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], mean_confidence: 0.79 } };
    assert.equal(parseFileQuality(hand)?.degraded, true, "still flagged");
    assert.equal(canReread(hand), false);
    assert.equal(canReread({ ...hand, quality: { ocr_used: true, warnings: ["low_ocr_confidence"], mean_confidence: 0.3 } }), false);
});

test("with the vision lane on, weak pages the vision model has NOT read can be read again; the same pixels are not re-read otherwise", () => {
    // tpc_brochure.pdf: read before the vision lane existed — pages 10 and 15 are still flagged, nobody has re-read them.
    const flagged = { status: "done", blob_ext: ".pdf", quality: { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], mean_confidence: 0.9, low_confidence_pages: [10, 15] } };
    assert.equal(canReread(flagged), false, "lane unknown/off: the same pixels would give the same text");
    assert.equal(canReread(flagged, { weakPageVision: false }), false, "lane off");
    assert.equal(canReread(flagged, { weakPageVision: true }), true, "lane on: the vision model can read those pages now");
    assert.equal(canReread(JSON.stringify(flagged), { weakPageVision: true }), true, "meta as a string");
    // some pages already read, some not (the model did not reach them) → the rest are worth another pass
    const partial = { ...flagged, quality: { ...flagged.quality, vision_read_pages: [10] } };
    assert.equal(canReread(partial, { weakPageVision: true }), true);
    // every weak page already vision-read → nothing left to gain
    const covered = { ...flagged, quality: { ...flagged.quality, vision_read_pages: [10, 15] } };
    assert.equal(canReread(covered, { weakPageVision: true }), false);
    // a low-confidence reading with no page list gives the vision lane nothing to target
    const noPages = { status: "done", blob_ext: ".pdf", quality: { ocr_used: true, warnings: ["low_ocr_confidence"], mean_confidence: 0.7 } };
    assert.equal(canReread(noPages, { weakPageVision: true }), false);
    // never while it is being read, never without the stored original
    assert.equal(canReread({ ...flagged, status: "processing" }, { weakPageVision: true }), false);
    assert.equal(canReread({ ...flagged, blob_ext: "" }, { weakPageVision: true }), false);
});

test("the pages read with low confidence are named, in the UI language", () => {
    const q = parseFileQuality({ quality: { ocr_used: true, warnings: ["ocr_used", "low_ocr_confidence"], mean_confidence: 0.9, low_confidence_pages: [10, 15] } });
    assert.deepEqual(q?.low_pages, [10, 15]);
    assert.equal(qualityChip(q, false)?.label, "Low-confidence OCR on pages 10, 15 — the text there may contain errors");
    assert.equal(qualityChip(q, true)?.label, "OCR信頼度が低いページ: 10, 15（誤りを含む可能性があります）");
    const one = parseFileQuality({ quality: { ocr_used: true, warnings: ["low_ocr_confidence"], low_confidence_pages: [10] } });
    assert.equal(qualityChip(one, false)?.label, "Low-confidence OCR on page 10 — the text there may contain errors");
});

test("many weak pages are counted, not listed; no page information keeps the general wording", () => {
    // The sidecar lists at most 64 pages but states the true count.
    const many = Array.from({ length: 64 }, (_, i) => i + 1);
    const q = parseFileQuality({ quality: { ocr_used: true, warnings: ["low_ocr_confidence"], mean_confidence: 0.79, low_confidence_pages: many, low_confidence_page_count: 66 } });
    assert.equal(q?.low_page_count, 66);
    assert.equal(qualityChip(q, false)?.label, "Low-confidence OCR on 66 pages — the text may contain errors");
    assert.equal(qualityChip(q, true)?.label, "OCR信頼度が低いページ: 66件（誤りを含む可能性があります）");
    const none = parseFileQuality({ quality: { ocr_used: true, warnings: ["low_ocr_confidence"], mean_confidence: 0.79 } });
    assert.equal(qualityChip(none, false)?.label, "Low-confidence OCR — the text may contain errors");
});

test("junk in the weak-page list is ignored", () => {
    const q = parseFileQuality({ quality: { ocr_used: true, warnings: ["low_ocr_confidence"], low_confidence_pages: [0, -1, 2.5, "3", null, 7] } });
    assert.deepEqual(q?.low_pages, [7]);
});

// The Core BE reads the pages the OCR distrusts with the vision model and records them in quality.vision_read_pages.
const handwritten = (extra: Record<string, unknown> = {}) => ({
    ocr_used: true,
    warnings: ["ocr_used", "low_ocr_confidence"],
    mean_confidence: 0.79,
    low_confidence_pages: [1, 2, 3],
    low_confidence_page_count: 3,
    ...extra,
});

test("weak pages that the vision model re-read are no longer a warning: the chip says they were re-read", () => {
    const q = parseFileQuality({ quality: handwritten({ vision_read_pages: [1, 2, 3] }) });
    assert.equal(q?.degraded, false);
    assert.deepEqual(q?.vision_pages, [1, 2, 3]);
    assert.deepEqual(qualityChip(q, false), { kind: "ocr", label: "Low-confidence OCR pages re-read by the vision model (3 pages)" });
    assert.deepEqual(qualityChip(q, true), { kind: "ocr", label: "OCR信頼度の低い3ページを画像認識モデルで再読み取りしました" });
    assert.equal(canReread({ status: "done", blob_ext: ".pdf", quality: handwritten({ vision_read_pages: [1, 2, 3] }) }), false);
});

test("a single re-read page is not pluralised", () => {
    const q = parseFileQuality({ quality: handwritten({ low_confidence_pages: [2], low_confidence_page_count: 1, vision_read_pages: [2] }) });
    assert.equal(qualityChip(q, false)?.label, "Low-confidence OCR pages re-read by the vision model (1 page)");
});

test("pages the vision model did NOT reach stay flagged, and only they are named", () => {
    const q = parseFileQuality({ quality: handwritten({ vision_read_pages: [1, 2] }) });
    assert.equal(q?.degraded, true);
    assert.deepEqual(q?.low_pages, [3]);
    assert.equal(q?.low_page_count, 1);
    assert.equal(qualityChip(q, false)?.label, "Low-confidence OCR on page 3 — the text there may contain errors");
});

test("vision pages that were not weak do not hide a weak page, and junk is ignored", () => {
    const q = parseFileQuality({ quality: handwritten({ vision_read_pages: [9, 0, -1, 2.5, "1", null] }) });
    assert.deepEqual(q?.vision_pages, [9]);
    assert.equal(q?.degraded, true);
    assert.deepEqual(q?.low_pages, [1, 2, 3]);
});

test("a document the vision model re-read alongside unread pages is still a Read-again candidate", () => {
    const q = { ocr_used: true, warnings: ["ocr_used", "sparse_pages", "low_ocr_confidence"], empty_pages: [4], low_confidence_pages: [1], low_confidence_page_count: 1, vision_read_pages: [1] };
    assert.equal(canReread({ status: "done", blob_ext: ".pdf", quality: q }), true);
});
