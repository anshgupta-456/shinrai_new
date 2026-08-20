import { test } from "node:test";
import assert from "node:assert/strict";
import { TRANSCRIPT_CHUNK_MAX_CHARS } from "../../src/lib/transcriptChunks.ts";

test("transcript chunks are 1500 chars (Stage 5.3 speech is low-density)", () => {
    assert.equal(TRANSCRIPT_CHUNK_MAX_CHARS, 1500);
});
