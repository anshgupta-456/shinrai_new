/**
 * citation-ladder.smoke.mjs — P4·9 verifier gate (deterministic, no LLM).
 */
import assert from "node:assert/strict";
import { extractCitationRefs, verifyCitations } from "../src/lib/citationLadder.ts";

const citations = [
    {
        ref: 1,
        document_id: "doc-a",
        title: "A",
        chunk_id: "c1",
        chunk_index: 0,
        page_start: 1,
        page_end: 1,
        char_start: 0,
        char_end: 10,
        evidence_type: "chunk",
    },
    {
        ref: 2,
        document_id: "doc-b",
        title: "B",
        chunk_id: "c2",
        chunk_index: 1,
        page_start: 2,
        page_end: 2,
        char_start: 0,
        char_end: 10,
        evidence_type: "chunk",
    },
];

const answer = "Policy requires consent [1] and retention limits [2]. Also [9].";
const refs = extractCitationRefs(answer);
assert.deepEqual(refs, [1, 2, 9]);

const verdicts = verifyCitations(answer, citations);
assert.equal(verdicts.length, 3);
assert.equal(verdicts.find((v) => v.ref === 1)?.verdict, "supported");
assert.equal(verdicts.find((v) => v.ref === 9)?.verdict, "unsupported");

console.log("citation-ladder.smoke: ALL GREEN");
