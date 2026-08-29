/**
 * gradeEvidence.test.mts — TRUST verify uses stored/OCR text, never the model.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Handwritten scans often index zero GBrain chunks. The evidence check must
 * still run verifyGradesheet against sidecar OCR of the original blob when
 * indexed text is empty — and stay `unreadable` when that OCR is also empty.
 * It must never ask the genius that wrote the quotes to audit them.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    evidenceMetaFromText,
    plainTextFromIngestChunks,
    resolveSubmissionText,
} from "../../src/lib/gradeEvidence.ts";

const BODY = {
    submission_id: "file_scan",
    score: "4",
    per_question_json: JSON.stringify([
        {
            question_id: "q1",
            awarded: 4,
            max: 4,
            evidence_quote: "gadgets like tablets, smartphones",
        },
    ]),
};

test("empty submission text is unreadable, not a clean zero-flag sheet", () => {
    const meta = evidenceMetaFromText("file_scan", "", BODY);
    assert.equal(meta.state, "unreadable");
    assert.equal(meta.submission_id, "file_scan");
    assert.equal(meta.items, undefined);
});

test("whitespace-only text is the same as unread", () => {
    assert.equal(evidenceMetaFromText("file_scan", "  \n\t  ", BODY).state, "unreadable");
});

test("a quote that occurs in sidecar OCR verifies as ok", () => {
    const ocr = "Children spend gadgets like tablets, smartphones etc. They can cause health problems.";
    const meta = evidenceMetaFromText("file_scan", ocr, BODY);
    assert.equal(meta.state, "ok");
    assert.equal(meta.verified, 1);
    assert.equal(meta.items, 1);
});

test("§3.1: all flags near → ok_near, with the span for the teacher", () => {
    // The vision quote and the Paddle OCR disagree on ONE glyph (ー vs 一).
    const body = {
        submission_id: "file_scan",
        score: "3",
        per_question_json: JSON.stringify([
            {
                question_id: "q1",
                awarded: 3,
                max: 5,
                evidence_quote: "植物が光エネルギーを使って二酸化炭素と水から糖を作る反応です",
            },
        ]),
    };
    const ocr = "答え: 植物が光エネルギ一を使って二酸化炭素と水から糖を作る反応です。";
    const meta = evidenceMetaFromText("file_scan", ocr, body);
    assert.equal(meta.state, "ok_near");
    assert.equal(meta.near, 1);
    assert.equal(meta.flagged?.[0]?.evidence, "near");
    assert.ok(meta.flagged?.[0]?.near_span?.includes("エネルギ一"));
});

test("§3.1: near mixed with a genuine not_found stays review", () => {
    const body = {
        submission_id: "file_scan",
        score: "5",
        per_question_json: JSON.stringify([
            {
                question_id: "q1",
                awarded: 3,
                max: 5,
                evidence_quote: "植物が光エネルギーを使って二酸化炭素と水から糖を作る反応です",
            },
            { question_id: "q2", awarded: 2, max: 2, evidence_quote: "フランス革命は市民革命である" },
        ]),
    };
    const ocr = "答え: 植物が光エネルギ一を使って二酸化炭素と水から糖を作る反応です。";
    const meta = evidenceMetaFromText("file_scan", ocr, body);
    assert.equal(meta.state, "review");
    assert.equal(meta.near, 1);
});

test("a fabricated quote against recovered OCR is review, not unreadable", () => {
    const meta = evidenceMetaFromText("file_scan", "the student wrote nothing about gadgets", BODY);
    assert.equal(meta.state, "review");
    assert.equal(meta.verified, 0);
    assert.deepEqual(meta.flagged, [{ question_id: "q1", evidence: "not_found" }]);
});

test("indexed GBrain text wins; sidecar is only the empty-index fallback", () => {
    assert.equal(resolveSubmissionText("indexed transcript", "sidecar noise"), "indexed transcript");
    assert.equal(resolveSubmissionText("  ", "sidecar recovered quote"), "sidecar recovered quote");
    assert.equal(resolveSubmissionText("", ""), "");
});

test("ingest chunks concatenate text/content the same way GBrain indexing does", () => {
    const text = plainTextFromIngestChunks([
        { text: "gadgets like tablets, smartphones" },
        { content: "They can cause health problems" },
        { text: "   " },
        null,
        { other: "ignored" },
    ]);
    assert.match(text, /gadgets like tablets, smartphones/);
    assert.match(text, /They can cause health problems/);
    assert.ok(!text.includes("ignored"));
});
