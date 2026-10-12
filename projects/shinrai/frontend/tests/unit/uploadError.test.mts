import { test } from "node:test";
import assert from "node:assert/strict";
import { uploadErrorMessage } from "../../src/lib/uploadError.ts";

const tooLarge = (limit?: number) =>
    new Error(
        `ingest 413: ${JSON.stringify({ error: "payload_too_large", ...(limit ? { limit_bytes: limit } : {}), message: "the file exceeds the upload limit" })}`,
    );

test("an oversized upload says so and names the limit, in the UI language", () => {
    assert.equal(uploadErrorMessage(tooLarge(100 * 1024 * 1024), false, "Ingest failed"), "This file is larger than the 100 MB upload limit.");
    assert.equal(uploadErrorMessage(tooLarge(100 * 1024 * 1024), true, "取り込みに失敗しました"), "ファイルがアップロード上限（100 MB）を超えています。");
});

test("a limit that is not a whole number of megabytes is shown plainly", () => {
    assert.match(uploadErrorMessage(tooLarge(512 * 1024), false, "x"), /0\.5 MB/);
});

test("without a stated limit it still says the file is too large", () => {
    assert.equal(uploadErrorMessage(tooLarge(), false, "x"), "This file is larger than the upload limit.");
    assert.equal(uploadErrorMessage(tooLarge(), true, "x"), "ファイルがアップロード上限を超えています。");
});

test("the parser's own 413 (sidecar wording, not JSON) is read as too large as well", () => {
    const err = new Error('ingest 413: {"detail":{"en":"file exceeds the 20MB upload cap","ja":"ファイルが上限 20MB を超えています"}}');
    assert.equal(uploadErrorMessage(err, false, "x"), "This file is larger than the 20 MB upload limit.");
});

test("every other failure keeps its message, and a non-error uses the fallback", () => {
    assert.equal(uploadErrorMessage(new Error("ingest network error"), false, "Ingest failed"), "ingest network error");
    assert.equal(uploadErrorMessage(new Error("ingest 500: {}"), false, "Ingest failed"), "ingest 500: {}");
    assert.equal(uploadErrorMessage("boom", false, "Ingest failed"), "Ingest failed");
    assert.equal(uploadErrorMessage(undefined, true, "取り込みに失敗しました"), "取り込みに失敗しました");
});
