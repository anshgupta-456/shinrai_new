/**
 * examPaper.test.mts — deterministic exam validation (E2.3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The defect that matters most is a key that identifies no choice: the question
 * cannot be marked, and it is invisible on a read-through. The answer-matching
 * rules here MIRROR frontend/src/lib/examQuestions.ts::isCorrectOption, so the
 * card never warns about a key the UI highlights, or stays silent about one it
 * cannot.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { parseExamPaper, verifyExamPaper } from "../../src/lib/examPaper.ts";
import {
    type ExamQuestion,
    examTypeCounts,
    pointsOf,
    questionTypeOf,
} from "../../../shared/educationContract.ts";

/**
 * The Python half of this rule (agents/shinrai/tools/exam_publish.py::_item_type)
 * writes the summary on the approval card the teacher SEALS. It drifted from
 * questionTypeOf: it matched only "___", so every Japanese blank notation read
 * as short_answer on the card and fill_blank on the published record. Both
 * sides now assert against the same fixture; the Python half is pinned by
 * agents/shinrai/tests/test_exam_question_type_parity.py.
 */
const typeCases = JSON.parse(
    readFileSync(
        new URL("../../../shared/exam-question-type-cases.json", import.meta.url),
        "utf8",
    ),
) as { cases: { type: string; why: string; q: ExamQuestion }[] };

const codes = (qs: Parameters<typeof verifyExamPaper>[0]) =>
    verifyExamPaper(qs).issues.map((i) => `${i.index}:${i.code}`);

test("a well-formed paper is clean", () => {
    const v = verifyExamPaper([
        { stem: "光合成とは何か。", choices: ["呼吸", "糖の生成"], answer: "B", points: 5 },
        { stem: "2x + 1 = 7. Solve for x.", answer: "3", points: 5 },
    ]);
    assert.deepEqual(v.issues, []);
    assert.equal(v.clean, true);
    assert.equal(v.questions, 2);
    assert.equal(v.total_points, 10);
});

test("a key that matches no choice is caught — the invisible defect", () => {
    assert.deepEqual(
        codes([{ stem: "Pick one", choices: ["alpha", "beta"], answer: "gamma" }]),
        ["1:answer_not_in_choices"],
    );
    // …and every form the UI accepts must NOT be flagged.
    for (const answer of ["A", "B", "0", "1", "beta", "B. beta"]) {
        assert.deepEqual(
            codes([{ stem: "Pick one", choices: ["alpha", "beta"], answer }]),
            [],
            `answer ${answer} should match a choice`,
        );
    }
});

test("free-text questions are not judged against choices", () => {
    // No choices → an answer of any shape is legitimate; only its absence is not.
    assert.deepEqual(codes([{ stem: "Explain photosynthesis.", answer: "長い記述" }]), []);
    assert.deepEqual(codes([{ stem: "Explain photosynthesis." }]), ["1:no_answer"]);
});

test("structural defects a teacher would otherwise catch by hand", () => {
    assert.deepEqual(codes([{ choices: ["a", "b"], answer: "A" }]), ["1:no_stem"]);
    assert.deepEqual(codes([{ stem: "Q", choices: ["only"], answer: "only" }]), ["1:single_choice"]);
    assert.deepEqual(
        codes([{ stem: "Q", choices: ["same", "SAME "], answer: "A" }]),
        ["1:duplicate_choices"],
    );
});

test("the same question twice on one paper is flagged once, on the repeat", () => {
    const v = codes([
        { stem: "光合成とは何か。", answer: "A", choices: ["x", "y"] },
        { stem: "  光合成とは   何か。 ", answer: "A", choices: ["x", "y"] },
    ]);
    // Formatting is not the defect; the repetition is. Flagged on #2, not #1.
    assert.deepEqual(v, ["2:duplicate_question"]);
});

test("points: absent is silence, malformed is a finding", () => {
    // A paper with no points at all is a choice, not an error — total is null.
    const none = verifyExamPaper([{ stem: "Q", answer: "a" }]);
    assert.deepEqual(none.issues, []);
    assert.equal(none.total_points, null);

    const bad = verifyExamPaper([{ stem: "Q", answer: "a", points: -3 }]);
    assert.deepEqual(bad.issues.map((i) => i.code), ["bad_points"]);
    assert.equal(bad.total_points, null);

    // Numeric strings are fine — the moat body stringifies everything.
    assert.equal(verifyExamPaper([{ stem: "Q", answer: "a", points: "4" }]).total_points, 4);
});

test("parseExamPaper is tolerant about shape, strict about substance", () => {
    assert.equal(parseExamPaper('[{"stem":"Q","answer":"a"}]').length, 1);
    assert.equal(parseExamPaper({ questions: [{ stem: "Q" }] }).length, 1);
    assert.equal(parseExamPaper('{"items":[{"stem":"Q"}]}').length, 1);
    assert.equal(parseExamPaper(["a bare string question"])[0].stem, "a bare string question");
    // Unusable input reads as NO questions — never as a valid paper.
    for (const bad of ["not json", null, 42, undefined]) {
        assert.deepEqual(parseExamPaper(bad), []);
    }
});

test("an empty paper is never clean", () => {
    const v = verifyExamPaper([]);
    assert.equal(v.clean, false, "zero questions must not read as a validated exam");
    assert.equal(v.questions, 0);
});

test("every issue carries the position the teacher sees", () => {
    const v = verifyExamPaper([
        { stem: "ok", answer: "A", choices: ["x", "y"] },
        { stem: "bad key", answer: "zzz", choices: ["x", "y"] },
        { answer: "A", choices: ["x", "y"] },
    ]);
    assert.deepEqual(v.issues, [
        { index: 2, code: "answer_not_in_choices" },
        { index: 3, code: "no_stem" },
    ]);
});

test("question type is declared when present and inferred when omitted", () => {
    assert.equal(
        questionTypeOf({ type: "short_answer", stem: "Why?", choices: ["A", "B", "C", "D"] }),
        "short_answer",
        "declared type wins even if choices look like MCQ",
    );
    assert.equal(questionTypeOf({ type: "essay", stem: "Discuss." }), "essay");
    assert.equal(questionTypeOf({ stem: "Pick", choices: ["alpha", "beta"] }), "mcq");
    assert.equal(questionTypeOf({ stem: "T or F", choices: ["True", "False"] }), "true_false");
    assert.equal(questionTypeOf({ stem: "Fill ____ the blank", answer: "in" }), "fill_blank");
    assert.equal(questionTypeOf({ stem: "Explain photosynthesis.", answer: "sugar" }), "short_answer");
    assert.equal(pointsOf({ points: "4" }), 4);
    assert.equal(pointsOf({ points: 2 }), 2);
    assert.equal(pointsOf({}), null);
    assert.deepEqual(
        examTypeCounts([
            { type: "mcq", choices: ["a", "b"] },
            { stem: "short", answer: "x" },
            { type: "essay", stem: "Discuss." },
        ]),
        { mcq: 1, short_answer: 1, essay: 1 },
    );
});

test("questionTypeOf agrees with the shared cross-language fixture", () => {
    // A fixture that failed to load would make every case below vacuous.
    assert.ok(typeCases.cases.length >= 20);
    const kinds = new Set(typeCases.cases.map((c) => c.type));
    for (const k of ["mcq", "true_false", "fill_blank", "short_answer"]) {
        assert.ok(kinds.has(k), `fixture lost coverage of ${k}`);
    }
    for (const { q, type, why } of typeCases.cases) {
        assert.equal(questionTypeOf(q), type, why);
    }
});

test("the Japanese blank forms are the regression this pins", () => {
    for (const stem of [
        "明治維新は（　）年に始まった。",
        "光合成は【　】で行われる。",
        "空欄に適切な語を入れなさい。",
        "The capital of Japan is (   ).",
    ]) {
        assert.equal(questionTypeOf({ stem }), "fill_blank", stem);
    }
});
