/**
 * gradeCorrection.test.mts — teacher numbers remint without the model (E-005).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A grade lands on a student. When the teacher edits awards on the card, Core
 * must mint a NEW grading_commit from those numbers. The model is not in that
 * loop: evidence_quote stays verbatim, score is the arithmetic sum, and an
 * out-of-bounds or unknown-id edit fails closed. The teacher still seals.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { mintActionIntent } from "../../src/lib/actionIntent.ts";
import {
    GradeCorrectionError,
    applyGradeCorrections,
    mintCorrectedGradingCommit,
} from "../../src/lib/gradeCorrection.ts";
import { verifiedDraftBody, verifyApprovalToken } from "../../src/lib/moat.ts";

const QUOTE_Q1 = "植物が光エネルギーを使って二酸化炭素と水から糖を作る反応です。";
const QUOTE_Q2 = "毎月25日です。";

function originalBody(over: Record<string, string> = {}): Record<string, string> {
    return {
        submission_id: "file_abc",
        score: "15",
        rubric_notes: "model notes",
        per_question_json: JSON.stringify([
            {
                question_id: "q1",
                prompt: "光合成とは何か。",
                awarded: 10,
                max: 10,
                evidence_quote: QUOTE_Q1,
                rubric_criterion: "正確さ",
            },
            {
                question_id: "q2",
                prompt: "賃料の支払期限は。",
                awarded: 5,
                max: 10,
                evidence_quote: QUOTE_Q2,
                clarify_code: "ambiguous_answer",
            },
        ]),
        ...over,
    };
}

test("applyGradeCorrections keeps evidence_quote byte-identical and sets score to the sum", () => {
    const out = applyGradeCorrections(originalBody(), [
        { question_id: "q1", awarded: 8 },
        { question_id: "q2", awarded: 4 },
    ]);
    assert.equal(out.score, 12);
    assert.equal(out.body.score, "12");
    assert.equal(out.body.submission_id, "file_abc");
    assert.equal(out.items[0].evidence_quote, QUOTE_Q1);
    assert.equal(out.items[1].evidence_quote, QUOTE_Q2);
    assert.equal(out.items[0].awarded, 8);
    assert.equal(out.items[1].awarded, 4);
    assert.equal(out.items[0].prompt, "光合成とは何か。");
    assert.equal(out.items[0].max, 10);
    const parsed = JSON.parse(out.body.per_question_json) as Array<{ evidence_quote: string }>;
    assert.equal(parsed[0].evidence_quote, QUOTE_Q1);
    assert.equal(parsed[1].evidence_quote, QUOTE_Q2);
});

test("unspecified items keep their original award", () => {
    const out = applyGradeCorrections(originalBody(), [{ question_id: "q1", awarded: 7 }]);
    assert.equal(out.items[0].awarded, 7);
    assert.equal(out.items[1].awarded, 5);
    assert.equal(out.score, 12);
});

test("a teacher note lands in rubric_notes, never in evidence_quote", () => {
    const out = applyGradeCorrections(originalBody(), [
        { question_id: "q2", awarded: 3, note: "partial credit — hedge" },
    ]);
    assert.equal(out.items[1].evidence_quote, QUOTE_Q2);
    assert.match(out.body.rubric_notes, /q2: partial credit — hedge/);
    assert.doesNotMatch(out.body.per_question_json, /partial credit/);
});

test("resolving a clarify item drops the clarify_code", () => {
    const out = applyGradeCorrections(originalBody(), [{ question_id: "q2", awarded: 3 }]);
    assert.equal(out.items[1].clarify_code, undefined);
});

test("awarded above max fails closed", () => {
    assert.throws(
        () => applyGradeCorrections(originalBody(), [{ question_id: "q1", awarded: 11 }]),
        (err: unknown) => {
            assert.ok(err instanceof GradeCorrectionError);
            assert.equal(err.code, "out_of_bounds");
            return true;
        },
    );
});

test("negative awarded fails closed", () => {
    assert.throws(
        () => applyGradeCorrections(originalBody(), [{ question_id: "q1", awarded: -1 }]),
        (err: unknown) => {
            assert.ok(err instanceof GradeCorrectionError);
            assert.equal(err.code, "out_of_bounds");
            return true;
        },
    );
});

test("unknown question_id fails closed", () => {
    assert.throws(
        () => applyGradeCorrections(originalBody(), [{ question_id: "q99", awarded: 1 }]),
        (err: unknown) => {
            assert.ok(err instanceof GradeCorrectionError);
            assert.equal(err.code, "unknown_question_id");
            return true;
        },
    );
});

test("empty corrections and a missing sheet fail closed", () => {
    assert.throws(
        () => applyGradeCorrections(originalBody(), []),
        (err: unknown) => err instanceof GradeCorrectionError && err.code === "empty_corrections",
    );
    assert.throws(
        () => applyGradeCorrections({ ...originalBody(), per_question_json: "[]" }, [
            { question_id: "q1", awarded: 1 },
        ]),
        (err: unknown) => err instanceof GradeCorrectionError && err.code === "empty_sheet",
    );
    assert.throws(
        () => applyGradeCorrections({ ...originalBody(), submission_id: "" }, [
            { question_id: "q1", awarded: 1 },
        ]),
        (err: unknown) => err instanceof GradeCorrectionError && err.code === "missing_submission",
    );
});

test("non-finite awarded fails closed", () => {
    assert.throws(
        () => applyGradeCorrections(originalBody(), [{ question_id: "q1", awarded: Number.NaN }]),
        (err: unknown) => err instanceof GradeCorrectionError && err.code === "invalid_awarded",
    );
});

test("mintCorrectedGradingCommit signs a NEW draft; quotes unchanged; not auto-approved", () => {
    const prev = process.env.SHINRAI_MOAT_SECRET;
    const secret = "grade-correction-unit-secret-32b!!!!";
    process.env.SHINRAI_MOAT_SECRET = secret;
    try {
        const signed = mintCorrectedGradingCommit({
            tenant: "tenant-edu-0001",
            product: "education",
            body: originalBody(),
            corrections: [
                { question_id: "q1", awarded: 9 },
                { question_id: "q2", awarded: 2 },
            ],
        });
        assert.match(signed.draft_id, /^draft_[0-9a-f]{32}$/);
        assert.equal(signed.action_kind, "grading_commit");
        const verdict = verifyApprovalToken(signed.token, secret);
        assert.equal(verdict.ok, true);
        assert.equal(verdict.payload?.draft_id, signed.draft_id);
        assert.equal(verdict.payload?.action_kind, "grading_commit");
        const body = verifiedDraftBody(signed.token, { secret });
        assert.ok(body);
        assert.equal(body.score, "11");
        assert.equal(body.submission_id, "file_abc");
        const items = JSON.parse(body.per_question_json) as Array<{
            question_id: string;
            awarded: number;
            evidence_quote: string;
        }>;
        assert.equal(items[0].evidence_quote, QUOTE_Q1);
        assert.equal(items[1].evidence_quote, QUOTE_Q2);
        assert.equal(items[0].awarded, 9);
        assert.equal(items[1].awarded, 2);
        // The mint is a pending card. Nothing here lands a grade.
        assert.equal("outcome" in signed, false);
        // And mintActionIntent still works on the same secret (B6 path).
        assert.ok(mintActionIntent);
    } finally {
        if (prev === undefined) delete process.env.SHINRAI_MOAT_SECRET;
        else process.env.SHINRAI_MOAT_SECRET = prev;
    }
});
