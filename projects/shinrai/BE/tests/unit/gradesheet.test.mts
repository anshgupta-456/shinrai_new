/**
 * gradesheet.test.mts — the reviewable grade IR + its evidence guard (E1.1/E1.2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A grade is the one output in this product that lands on a real person, so the
 * rule is the Action layer's, applied to schoolwork: the model may point at what
 * the student wrote, it may never supply it. These tests pin that a fabricated
 * quote cannot pass, that a legitimately SHORT Japanese answer still can, and
 * that a sheet whose parts do not add up to its total says so.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    MIN_QUOTE_CHARS_SHORT_ANSWER,
    parseGradesheet,
    verifyGradesheet,
} from "../../src/lib/gradesheet.ts";
import { MIN_QUOTE_CHARS, quoteOccursIn } from "../../src/lib/actions/reasoning.ts";

const SUBMISSION = [
    "設問1: 光合成とは何か。",
    "答え: 植物が光エネルギーを使って二酸化炭素と水から糖を作る反応です。",
    "設問2: 賃料の支払期限は。",
    "答え: 毎月25日です。",
    "Q3: Solve for x in 2x + 1 = 7.",
    "Answer: x = 3",
].join("\n");

test("parseGradesheet accepts the shapes a model actually emits", () => {
    const asArray = parseGradesheet([{ question_id: "q1", awarded: 5, max: 10 }]);
    assert.equal(asArray.length, 1);

    // A JSON string is the declared contract (the moat body is string leaves only).
    assert.equal(parseGradesheet('[{"question_id":"q1","awarded":5,"max":10}]').length, 1);

    // Nested under items/questions — a common model habit.
    assert.equal(parseGradesheet({ items: [{ id: "q1", awarded: 1, max: 2 }] }).length, 1);
    assert.equal(parseGradesheet('{"questions":[{"awarded":1,"max":2}]}').length, 1);

    // Alternate award/max spellings.
    const alt = parseGradesheet([{ question_id: "q1", points: 3, out_of: 4 }]);
    assert.equal(alt[0].awarded, 3);
    assert.equal(alt[0].max, 4);

    // Numeric strings survive (the body coerces everything to strings).
    assert.equal(parseGradesheet('[{"question_id":"q1","awarded":"7","max":"10"}]')[0].awarded, 7);

    // Missing question_id gets a positional one rather than being dropped.
    assert.equal(parseGradesheet([{ awarded: 1, max: 1 }])[0].question_id, "q1");
});

test("parseGradesheet is strict about substance: no numbers, no item", () => {
    assert.deepEqual(parseGradesheet([{ question_id: "q1" }]), []);
    assert.deepEqual(parseGradesheet([{ question_id: "q1", awarded: "full marks", max: 10 }]), []);
    // Unusable input must read as NO items — never as a passing sheet.
    assert.deepEqual(parseGradesheet("not json"), []);
    assert.deepEqual(parseGradesheet(null), []);
    assert.deepEqual(parseGradesheet(42), []);
    assert.deepEqual(parseGradesheet([1, "x", null]), []);
});

test("a verbatim quote verifies; a fabricated one is flagged", () => {
    const v = verifyGradesheet(
        [
            { question_id: "q1", awarded: 10, max: 10, evidence_quote: "光エネルギーを使って二酸化炭素と水から糖を作る" },
            { question_id: "q2", awarded: 10, max: 10, evidence_quote: "答え: 植物は夜に糖を消費します" },
        ],
        SUBMISSION,
    );
    assert.equal(v.verified, 1);
    assert.deepEqual(v.flagged, [{ question_id: "q2", evidence: "not_found" }]);
    assert.equal(v.items, 2);
});

test("a short JA answer still counts as evidence — the reason the floor was lowered", () => {
    // 「毎月25日です」is 7 chars: real evidence, but below the prose floor of 12.
    assert.ok("毎月25日です".length < MIN_QUOTE_CHARS);
    assert.ok("毎月25日です".length >= MIN_QUOTE_CHARS_SHORT_ANSWER);

    const v = verifyGradesheet(
        [{ question_id: "q2", awarded: 5, max: 5, evidence_quote: "毎月25日です" }],
        SUBMISSION,
    );
    assert.equal(v.verified, 1);
    assert.deepEqual(v.flagged, []);

    // …and the Action layer's own default is untouched by that change.
    assert.equal(quoteOccursIn("毎月25日です", SUBMISSION), null);
    assert.equal(quoteOccursIn("毎月25日です", SUBMISSION, MIN_QUOTE_CHARS_SHORT_ANSWER), "毎月25日です");
});

test("absent and unusably-short evidence are distinguished, never silently passed", () => {
    const v = verifyGradesheet(
        [
            { question_id: "q1", awarded: 1, max: 1 },
            { question_id: "q2", awarded: 1, max: 1, evidence_quote: "は" },
        ],
        SUBMISSION,
    );
    assert.equal(v.verified, 0);
    assert.deepEqual(v.flagged, [
        { question_id: "q1", evidence: "absent" },
        { question_id: "q2", evidence: "too_short" },
    ]);
});

test("a one-digit answer on its own line is evidence, not too_short", () => {
    const sheet = ["Q1 photosynthesis", "I don't know.", "", "Q2 2+2", "5"].join("\n");
    const ok = verifyGradesheet(
        [{ question_id: "q2", awarded: 0, max: 1, evidence_quote: "5" }],
        sheet,
    );
    assert.equal(ok.verified, 1);
    assert.deepEqual(ok.flagged, []);

    // Trailing punctuation on the line is still the student's answer.
    const dotted = verifyGradesheet(
        [{ question_id: "q2", awarded: 0, max: 1, evidence_quote: "5" }],
        "Q2 2+2\n5.\n",
    );
    assert.equal(dotted.verified, 1);

    // Compact algebra is 3 chars — the floor used to treat "x=3" as uncheckable.
    const algebra = verifyGradesheet(
        [{ question_id: "q3", awarded: 1, max: 1, evidence_quote: "x=3" }],
        "Q3\nx=3\n",
    );
    assert.equal(algebra.verified, 1);

    // "5" must not verify by hiding inside 25 — that is the floor's real job.
    const buried = verifyGradesheet(
        [{ question_id: "q2", awarded: 0, max: 1, evidence_quote: "5" }],
        "Q2 2+2\n25\n",
    );
    assert.equal(buried.verified, 0);
    assert.deepEqual(buried.flagged, [{ question_id: "q2", evidence: "too_short" }]);
});

test("case and whitespace do not defeat verification", () => {
    const v = verifyGradesheet(
        [{ question_id: "q3", awarded: 2, max: 2, evidence_quote: "  ANSWER:   x = 3  " }],
        SUBMISSION,
    );
    assert.equal(v.verified, 1);
});

test("arithmetic the teacher would have to catch by hand", () => {
    const items = [
        { question_id: "q1", awarded: 4, max: 5 },
        { question_id: "q2", awarded: 3, max: 5 },
    ];
    const matching = verifyGradesheet(items, SUBMISSION, 7);
    assert.equal(matching.awarded_total, 7);
    assert.equal(matching.max_total, 10);
    assert.equal(matching.score_matches_items, true);

    // The headline says 9, the items add to 7 — a real slip, caught for free.
    assert.equal(verifyGradesheet(items, SUBMISSION, 9).score_matches_items, false);

    // No headline supplied → nothing to compare, and we say so rather than guess.
    assert.equal(verifyGradesheet(items, SUBMISSION).score_matches_items, null);
    assert.equal(verifyGradesheet([], SUBMISSION, 5).score_matches_items, null);
});

test("an award outside [0, max] fails the bounds check", () => {
    assert.equal(verifyGradesheet([{ question_id: "q1", awarded: 3, max: 3 }], SUBMISSION).bounds_ok, true);
    assert.equal(verifyGradesheet([{ question_id: "q1", awarded: 4, max: 3 }], SUBMISSION).bounds_ok, false);
    assert.equal(verifyGradesheet([{ question_id: "q1", awarded: -1, max: 3 }], SUBMISSION).bounds_ok, false);
});

test("clarify codes are collected and deduped — the teacher's work queue", () => {
    const v = verifyGradesheet(
        [
            { question_id: "q1", awarded: 0, max: 5, clarify_code: "illegible" },
            { question_id: "q2", awarded: 0, max: 5, clarify_code: "illegible" },
            { question_id: "q3", awarded: 0, max: 5, clarify_code: "no_rubric_criterion" },
        ],
        SUBMISSION,
    );
    assert.deepEqual(v.clarify_codes, ["illegible", "no_rubric_criterion"]);
    // They are still flagged for missing evidence — a clarify code explains an
    // item, it does not excuse it.
    assert.equal(v.flagged.length, 3);
});

test("full marks on a hedge or truncated quote is flagged award_suspect", () => {
    const hedge = verifyGradesheet(
        [
            {
                question_id: "q1",
                awarded: 4,
                max: 4,
                evidence_quote: "解答: たぶん 認知症",
            },
        ],
        "解答: たぶん 認知症\n解答: 審査法",
    );
    assert.equal(hedge.verified, 0);
    assert.deepEqual(hedge.flagged, [
        { question_id: "q1", evidence: "award_suspect", quote: "解答: たぶん 認知症" },
    ]);

    // Same quote with PARTIAL credit is fine — the award matches the hedge.
    const partial = verifyGradesheet(
        [{ question_id: "q1", awarded: 2, max: 4, evidence_quote: "解答: たぶん 認知症" }],
        "解答: たぶん 認知症",
    );
    assert.equal(partial.verified, 1);
    assert.deepEqual(partial.flagged, []);

    const truncated = verifyGradesheet(
        [{ question_id: "q2", awarded: 5, max: 5, evidence_quote: "グルコース-..." }],
        "解答: グルコース-...",
    );
    assert.equal(truncated.flagged[0]?.evidence, "award_suspect");
});

test("blank markers with marks awarded are blank_credit", () => {
    const v = verifyGradesheet(
        [{ question_id: "q1", awarded: 3, max: 5, evidence_quote: "解答: 未回答" }],
        "解答: 未回答",
    );
    assert.deepEqual(v.flagged, [{ question_id: "q1", evidence: "blank_credit" }]);

    const idk = verifyGradesheet(
        [{ question_id: "q1", awarded: 4, max: 4, evidence_quote: "I don't know." }],
        "Q1 photosynthesis\nI don't know.\n",
    );
    assert.deepEqual(idk.flagged, [{ question_id: "q1", evidence: "blank_credit" }]);
});

test("marks on an unanswered/blank rubric item are blank_credit even with a real quote", () => {
    // Live miss: hw-science-08-q5 awarded 4 by quoting the essay on a
    // "was this area left blank?" item. Quote-occurrence cannot catch that —
    // the award is the lie. Flag for the teacher; never rubber-stamp.
    const submission =
        "The author concludes that the widespread use of modern technology cannot be the main reason for health problems.";
    const v = verifyGradesheet(
        [
            {
                question_id: "hw-science-08-q5",
                prompt: "Was question area left blank / unanswered?",
                awarded: 4,
                max: 4,
                evidence_quote: "widespread use of modern technology",
                rubric_criterion: "Blank → 0. This page has writing; do not award marks for a blank claim.",
            },
        ],
        submission,
    );
    assert.deepEqual(v.flagged, [{ question_id: "hw-science-08-q5", evidence: "blank_credit" }]);
    assert.equal(v.verified, 0);
});

test("an extractive item whose quote happens to contain 'blank' is still verified", () => {
    const v = verifyGradesheet(
        [
            {
                question_id: "q1",
                prompt: "Does the student mention photosynthesis?",
                awarded: 4,
                max: 4,
                evidence_quote: "fill in the blank with chlorophyll",
            },
        ],
        "fill in the blank with chlorophyll",
    );
    assert.equal(v.verified, 1);
    assert.deepEqual(v.flagged, []);
});

test("a clean full-credit quote is still verified", () => {
    const v = verifyGradesheet(
        [{ question_id: "q2", awarded: 5, max: 5, evidence_quote: "毎月25日です" }],
        SUBMISSION,
    );
    assert.equal(v.verified, 1);
    assert.deepEqual(v.flagged, []);
});

test("every item is classified — the sheet is never silently shortened", () => {
    const items = parseGradesheet(
        '[{"question_id":"q1","awarded":1,"max":1,"evidence_quote":"毎月25日です"},' +
            '{"question_id":"q2","awarded":1,"max":1,"evidence_quote":"invented text"},' +
            '{"question_id":"q3","awarded":1,"max":1}]',
    );
    const v = verifyGradesheet(items, SUBMISSION);
    assert.equal(v.items, 3);
    assert.equal(v.verified + v.flagged.length, 3);
});

test("the alias set the FE must mirror — divergence here silently hides a flag", () => {
    // REGRESSION (review finding, 2026-08-23): ApprovalDetail.tsx re-implements
    // this parse, and the evidence verdict is keyed by the id THIS parser
    // resolves. If the two disagree on an alias or on the id fallback, a row
    // whose quote was NOT found renders clean and the teacher seals a
    // fabricated grade. Pin the contract both sides must satisfy.
    const items = parseGradesheet(
        JSON.stringify([
            { id: "設問1", score: 2, out_of: 5, quote: "毎月25日です", criterion: "正確さ" },
        ]),
    );
    assert.equal(items.length, 1);
    assert.equal(items[0].question_id, "設問1", "id alias must resolve, not fall back to q1");
    assert.equal(items[0].awarded, 2);
    assert.equal(items[0].max, 5);
    assert.equal(items[0].evidence_quote, "毎月25日です");
    assert.equal(items[0].rubric_criterion, "正確さ");

    // …and the flag lands on that same resolved id.
    const v = verifyGradesheet(
        parseGradesheet(JSON.stringify([{ id: "設問1", score: 2, out_of: 5, quote: "not in the work" }])),
        SUBMISSION,
    );
    assert.deepEqual(v.flagged, [{ question_id: "設問1", evidence: "not_found" }]);
});

/* ------------------------------------------------------------------------- *
 * §3.1 tolerant tier — near matches for OCR divergence, never for facts.
 * ------------------------------------------------------------------------- */

test("near: one-character CJK OCR divergence is near, not not_found", () => {
    // The submission OCR read the chōonpu ー as the kanji 一 — the classic
    // Paddle-vs-vision handwriting disagreement. The quote is real; the
    // engines differ on one glyph.
    const ocrSource = "答え: 植物が光エネルギ一を使って二酸化炭素と水から糖を作る反応です。";
    const quote = "植物が光エネルギーを使って二酸化炭素と水から糖を作る反応です";
    const [item] = parseGradesheet([{ question_id: "q1", awarded: 3, max: 5, evidence_quote: quote }]);
    const v = verifyGradesheet([item], ocrSource);
    assert.equal(v.near, 1);
    assert.equal(v.verified, 0);
    assert.equal(v.flagged.length, 1);
    assert.equal(v.flagged[0].evidence, "near");
    // The teacher sees what the submission actually reads at that span.
    assert.ok(v.flagged[0].near_span?.includes("エネルギ一"));
});

test("near: digits are NEVER fuzzy — a different number is a different answer", () => {
    // 25日 vs 26日 is one character apart, exactly like an OCR slip — but it is
    // a different ANSWER. The digit guard must keep this not_found.
    const [item] = parseGradesheet([
        { question_id: "q1", awarded: 2, max: 2, evidence_quote: "毎月25日です" },
    ]);
    const v = verifyGradesheet([item], "答え: 毎月26日です。");
    assert.equal(v.near, 0);
    assert.deepEqual(v.flagged.map((f) => f.evidence), ["not_found"]);
});

test("near: EN token divergence (inserted word) matches via Jaccard", () => {
    const quote = "photosynthesis converts light energy into chemical energy";
    const source = "Answer: photosynthesis converts the light energy into chemical energy.";
    const [item] = parseGradesheet([{ question_id: "q1", awarded: 3, max: 5, evidence_quote: quote }]);
    const v = verifyGradesheet([item], source);
    assert.equal(v.near, 1);
    assert.equal(v.flagged[0].evidence, "near");
});

test("near: small edit-distance OCR garble matches via the edit fallback", () => {
    const quote = "the boiling point of water is one hundred degrees";
    const source = "The boiling point of watre is one hundred degrees, he wrote.";
    const [item] = parseGradesheet([{ question_id: "q1", awarded: 4, max: 5, evidence_quote: quote }]);
    const v = verifyGradesheet([item], source);
    assert.equal(v.near, 1);
    assert.equal(v.flagged[0].evidence, "near");
});

test("near: unrelated text stays not_found — the tier is not a loophole", () => {
    const [item] = parseGradesheet([
        { question_id: "q1", awarded: 5, max: 5, evidence_quote: "フランス革命は市民革命である" },
    ]);
    const v = verifyGradesheet([item], SUBMISSION);
    assert.equal(v.near, 0);
    assert.deepEqual(v.flagged.map((f) => f.evidence), ["not_found"]);
});

test("near: full marks on a hedged near-quote is still award_suspect", () => {
    // The award_suspect doctrine outranks the tolerant tier: a hedge at max
    // marks is suspect whether the quote was verbatim or near.
    const [item] = parseGradesheet([
        { question_id: "q1", awarded: 5, max: 5, evidence_quote: "たぶん光合成の反応です" },
    ]);
    const v = verifyGradesheet([item], "答え: たぶん光含成の反応です。");
    assert.equal(v.near, 0);
    assert.deepEqual(v.flagged.map((f) => f.evidence), ["award_suspect"]);
});

test("near: verbatim sheets are untouched by the tier (typed cohort unchanged)", () => {
    const items = parseGradesheet([
        { question_id: "q1", awarded: 2, max: 5, evidence_quote: "毎月25日です" },
        { question_id: "q2", awarded: 1, max: 2, evidence_quote: "x = 3" },
    ]);
    const v = verifyGradesheet(items, SUBMISSION);
    assert.equal(v.verified, 2);
    assert.equal(v.near, 0);
    assert.deepEqual(v.flagged, []);
});
