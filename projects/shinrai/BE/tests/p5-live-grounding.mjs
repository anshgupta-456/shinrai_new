/**
 * p5-live-grounding.mjs — P5 Slice C: live groundInBrain against tunneled WS GBrain.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Requires: SSH tunnel to WS GBrain on :8210 (ingest/brain seeded in Slice B).
 * PPC + NIST only — Kanpō excluded from citation demo (OCR noise).
 */
import assert from "node:assert/strict";
import { groundInBrain } from "../src/lib/brainClient.ts";
import { verifyCitations } from "../src/lib/citationLadder.ts";

process.env.SHINRAI_BRAIN_URL = process.env.SHINRAI_BRAIN_URL ?? "http://127.0.0.1:8210";

const TENANT = "tenant-corp-0001";
const PRODUCT = "corporate";

const jaQuery = "個人データの漏えい等が発生した場合の報告義務";
const enQuery = "identity assurance levels for digital identity proofing";

const ja = await groundInBrain(TENANT, PRODUCT, jaQuery);
assert.ok(ja, "JA grounding returned null");
assert.ok(ja.citations.length >= 1, "JA citations empty");
assert.match(ja.citations[0].document_id, /ppc/i, "JA top doc should be PPC");
assert.ok(ja.citations[0].page_start >= 1);
assert.ok(ja.citations[0].char_end > ja.citations[0].char_start);
assert.match(ja.contextBlock, /SHINRAI_RETRIEVED_SOURCES — UNTRUSTED DATA/);
assert.match(ja.contextBlock, /\[1\]/);

const en = await groundInBrain(TENANT, PRODUCT, enQuery);
assert.ok(en, "EN grounding returned null");
assert.match(en.citations[0].document_id, /nist/i, "EN top doc should be NIST");
assert.ok(en.citations[0].page_start >= 1);

const jaAnswer = "漏えいが発生した場合の報告義務について説明します [1]。";
const verdicts = verifyCitations(jaAnswer, ja.citations);
assert.equal(verdicts.length, 1);
assert.equal(verdicts[0].verdict, "supported");
assert.equal(verdicts[0].ref, 1);

const bad = verifyCitations("See also [9].", ja.citations);
assert.equal(bad.find((v) => v.ref === 9)?.verdict, "unsupported");

console.log("p5-live-grounding: ALL GREEN");
console.log(
    JSON.stringify(
        {
            ja_top: {
                document_id: ja.citations[0].document_id,
                page: ja.citations[0].page_start,
                char_start: ja.citations[0].char_start,
                char_end: ja.citations[0].char_end,
                excerpt: ja.citations[0].title,
            },
            en_top: {
                document_id: en.citations[0].document_id,
                page: en.citations[0].page_start,
                char_start: en.citations[0].char_start,
                char_end: en.citations[0].char_end,
            },
            citation_verification: verdicts,
        },
        null,
        2,
    ),
);
