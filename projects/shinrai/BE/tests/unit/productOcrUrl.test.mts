/**
 * Product OCR origin — ingest/PixelRAG append /v1/parse.
 * SIL_PRODUCT_OCR_URL (plugin / local-first) falls back when compose
 * SHINRAI_UNLIMITED_OCR_URL is unset.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { productOcrBaseUrl } from "../../src/lib/localFirst/extract.ts";

test("compose Unlimited-OCR URL wins and is used as origin", () => {
    assert.equal(
        productOcrBaseUrl({ SHINRAI_UNLIMITED_OCR_URL: "http://shinrai-unlimited-ocr:9010" }),
        "http://shinrai-unlimited-ocr:9010",
    );
});

test("SIL plugin URL is accepted and /v1/parse is stripped", () => {
    assert.equal(
        productOcrBaseUrl({ SIL_PRODUCT_OCR_URL: "http://127.0.0.1:9010/v1/parse" }),
        "http://127.0.0.1:9010",
    );
});

test("Unlimited-OCR wins when both env names are set", () => {
    assert.equal(
        productOcrBaseUrl({
            SHINRAI_UNLIMITED_OCR_URL: "http://a:9010",
            SIL_PRODUCT_OCR_URL: "http://b:9010/v1/parse",
        }),
        "http://a:9010",
    );
});

test("unset stays null", () => {
    assert.equal(productOcrBaseUrl({}), null);
});
