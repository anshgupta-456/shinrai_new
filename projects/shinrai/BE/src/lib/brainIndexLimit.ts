/**
 * brainIndexLimit.ts — how much of one document the Brain indexes, and how long Core waits for it to finish.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found 2026-11-08: Core kept the first 400 chunks of every document (a cap from June) and dropped the rest without a word.
 * "Data Mining: The Textbook" (746 pages) and a 27-page terms-and-conditions file made mostly of tables were marked done with
 * exactly 400 chunks, their later pages never findable. The cap is now the Brain's own limit per document
 * (brain/shinrai_gbrain/guards.py MAX_CHUNKS_PER_DOC; a test reads it from there), and a document longer than that says how
 * much of it is searchable instead of losing its end in silence.
 */

/** GBrain refuses a document of more chunks than this (guards.py MAX_CHUNKS_PER_DOC). */
export const MAX_INDEX_CHUNKS = 5000;

export type IndexCap<T> = { kept: T[]; total: number; dropped: number };

/** The chunks the Brain will take, in document order, and how many were left out. */
export function capIndexChunks<T>(chunks: readonly T[]): IndexCap<T> {
    const kept = chunks.slice(0, MAX_INDEX_CHUNKS);
    return { kept, total: chunks.length, dropped: chunks.length - kept.length };
}

/** What a document longer than the Brain takes carries in its row (shown with its status on the Files page). */
export function partialIndexNote(kept: number, total: number): string {
    const n = (v: number) => v.toLocaleString("en-US");
    return `only the first ${n(kept)} of ${n(total)} parts of this document are searchable (the Brain's limit per document)`;
}

// Embedding is the long pole of an index call: measured 2026-11-08, the box embeds 32 chunks of ~1,000 characters in ~1 s
// (~30 chunks/s), so 400 chunks fitted in the old flat two minutes and 5,000 do not. fetch abandons a response that takes
// over 300 s whatever the signal says (lib/longPost.ts), so the wait stops just under that.
const MIN_INDEX_WAIT_MS = 120_000;
const MAX_INDEX_WAIT_MS = 290_000;
const PER_CHUNK_WAIT_MS = 60;

/** How long to wait for the Brain to index `chunks` chunks. */
export function brainIndexTimeoutMs(chunks: number): number {
    return Math.min(MAX_INDEX_WAIT_MS, Math.max(MIN_INDEX_WAIT_MS, Math.ceil(chunks) * PER_CHUNK_WAIT_MS));
}
