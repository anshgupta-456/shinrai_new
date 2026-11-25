/**
 * brainIndexLimit.test.mts — a long document reaches the Brain whole, or says what it left out.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found 2026-11-08: Core kept the first 400 chunks of every document and dropped the rest without a word. "Data Mining: The
 * Textbook" (746 pages) and a 27-page terms-and-conditions file made mostly of tables were both marked done with exactly 400
 * chunks: the later pages could never be found. GBrain itself takes 5,000 per document.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { MAX_INDEX_CHUNKS, brainIndexTimeoutMs, capIndexChunks, partialIndexNote } from "../../src/lib/brainIndexLimit.ts";

test("the cap is the Brain's own limit, read from the Brain's guards (one limit, not two that disagree)", () => {
    const guards = readFileSync(fileURLToPath(new URL("../../../brain/shinrai_gbrain/guards.py", import.meta.url)), "utf8");
    const m = /^MAX_CHUNKS_PER_DOC\s*=\s*(\d+)/m.exec(guards);
    assert.ok(m, "guards.py names MAX_CHUNKS_PER_DOC");
    assert.equal(MAX_INDEX_CHUNKS, Number(m[1]));
});

test("a document past the old 400 keeps every chunk", () => {
    const chunks = Array.from({ length: 450 }, (_, i) => i);
    const cap = capIndexChunks(chunks);
    assert.equal(cap.kept.length, 450);
    assert.equal(cap.total, 450);
    assert.equal(cap.dropped, 0);
});

test("a document longer than the Brain takes keeps the first part and counts what it dropped", () => {
    const chunks = Array.from({ length: MAX_INDEX_CHUNKS + 200 }, (_, i) => i);
    const cap = capIndexChunks(chunks);
    assert.equal(cap.kept.length, MAX_INDEX_CHUNKS);
    assert.deepEqual(cap.kept.slice(0, 3), [0, 1, 2], "in document order");
    assert.equal(cap.total, MAX_INDEX_CHUNKS + 200);
    assert.equal(cap.dropped, 200);
});

test("the note names both numbers", () => {
    const note = partialIndexNote(5000, 6200);
    assert.match(note, /5,000/);
    assert.match(note, /6,200/);
    assert.match(note, /searchable/);
});

test("the wait grows with the document and stays under fetch's own 300 s limit", () => {
    assert.equal(brainIndexTimeoutMs(10), 120_000, "a short document keeps the old two minutes");
    assert.ok(brainIndexTimeoutMs(3000) > 120_000, "3,000 chunks need more than two minutes at ~30 chunks/s");
    assert.ok(brainIndexTimeoutMs(3000) >= 3000 * 40, "with room to spare over the measured rate");
    assert.ok(brainIndexTimeoutMs(MAX_INDEX_CHUNKS) < 300_000, "undici gives up at 300 s whatever the signal says");
    assert.ok(brainIndexTimeoutMs(MAX_INDEX_CHUNKS) >= brainIndexTimeoutMs(3000));
});
