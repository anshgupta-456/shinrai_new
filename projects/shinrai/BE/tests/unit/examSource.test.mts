/**
 * examSource.test.mts — keyed-answer occurrence in the source material (E-006).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * examPaper.ts checks the paper against itself. This checks the keyed answer
 * against the source the exam claims to be authored from — the same quote-
 * occurrence law as grading evidence. It does NOT judge inference: a key that
 * is not a verbatim span is flagged for the teacher, never auto-rejected, and
 * a key that IS a span is not a claim that the question is "answerable".
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    parseSourceFileIds,
    verifyExamSource,
} from "../../src/lib/examSource.ts";

const SOURCE = [
    "光合成とは、植物が光エネルギーを使って二酸化炭素と水から糖を作る反応です。",
    "賃料の支払期限は毎月25日です。",
    "Solve 2x + 1 = 7. The solution is x = 3.",
].join("\n");

test("parseSourceFileIds accepts CSV and a JSON array string", () => {
    assert.deepEqual(parseSourceFileIds("file_a, file_b"), ["file_a", "file_b"]);
    assert.deepEqual(parseSourceFileIds('["file_a","file_b"]'), ["file_a", "file_b"]);
    assert.deepEqual(parseSourceFileIds(""), []);
    assert.deepEqual(parseSourceFileIds("  "), []);
});

test("a keyed choice that occurs in the source is verified", () => {
    const v = verifyExamSource(
        [
            {
                stem: "光合成とは何か。",
                choices: ["呼吸", "糖を作る反応"],
                answer: "B",
            },
        ],
        SOURCE,
    );
    assert.equal(v.state, "ok");
    assert.equal(v.checked, 1);
    assert.equal(v.verified, 1);
    assert.deepEqual(v.flagged, []);
});

test("letter keys resolve to the choice TEXT before checking", () => {
    // "B" itself is not in the source; the choice it names is.
    const v = verifyExamSource(
        [{ stem: "支払期限は。", choices: ["毎月1日", "毎月25日です"], answer: "B" }],
        SOURCE,
    );
    assert.equal(v.verified, 1);
    assert.deepEqual(v.flagged, []);
});

test("a keyed choice that does not occur in the source is flagged", () => {
    const v = verifyExamSource(
        [
            {
                stem: "光合成とは何か。",
                choices: ["呼吸", "夜に糖を消費する反応"],
                answer: "B",
            },
        ],
        SOURCE,
    );
    assert.equal(v.state, "review");
    assert.equal(v.verified, 0);
    assert.deepEqual(v.flagged, [{ index: 1, evidence: "source_not_found" }]);
});

test("free-text keyed answers are checked the same way", () => {
    const found = verifyExamSource(
        [{ stem: "支払期限は。", answer: "毎月25日です" }],
        SOURCE,
    );
    assert.equal(found.verified, 1);

    const missing = verifyExamSource(
        [{ stem: "支払期限は。", answer: "月末に支払うこと" }],
        SOURCE,
    );
    assert.deepEqual(missing.flagged, [{ index: 1, evidence: "source_not_found" }]);
});

test("too-short keys are skipped, not flagged as missing from the source", () => {
    // "3" would match almost any STEM sheet and would also fail the quote floor.
    // Either way it cannot be checked honestly, so it is counted and skipped.
    const v = verifyExamSource([{ stem: "Solve for x.", answer: "3" }], SOURCE);
    assert.equal(v.checked, 0);
    assert.equal(v.skipped_too_short, 1);
    assert.deepEqual(v.flagged, []);
    assert.equal(v.state, "ok");
});

test("empty source is unreadable — nothing can be stood behind", () => {
    const v = verifyExamSource(
        [{ stem: "Q", choices: ["糖を作る反応", "呼吸"], answer: "A" }],
        "   ",
    );
    assert.equal(v.state, "unreadable");
    assert.equal(v.checked, 0);
    assert.deepEqual(v.flagged, []);
});

test("an unresolved letter key is skipped (examPaper already flags it)", () => {
    const v = verifyExamSource(
        [{ stem: "Q", choices: ["alpha", "beta"], answer: "Z" }],
        SOURCE,
    );
    assert.equal(v.skipped_unresolved_key, 1);
    assert.deepEqual(v.flagged, []);
});

test("every checkable item is classified — the sheet is never silently shortened", () => {
    const v = verifyExamSource(
        [
            { stem: "Q1", choices: ["呼吸", "糖を作る反応"], answer: "B" },
            { stem: "Q2", choices: ["毎月1日", "invented deadline"], answer: "B" },
            { stem: "Q3", answer: "3" },
        ],
        SOURCE,
    );
    assert.equal(v.checked + v.skipped_too_short, 3);
    assert.equal(v.verified, 1);
    assert.equal(v.flagged.length, 1);
    assert.equal(v.flagged[0].index, 2);
});

test("a stem whose content does not occur in the source is flagged (D-008)", () => {
    const v = verifyExamSource(
        [
            {
                stem: "フランス革命の原因は何か。",
                choices: ["呼吸", "糖を作る反応"],
                answer: "B",
            },
        ],
        SOURCE,
    );
    assert.equal(v.state, "review");
    assert.ok(v.stem_flagged.some((f) => f.evidence === "stem_not_in_source"));
    assert.ok(v.flagged.some((f) => f.evidence === "stem_not_in_source"));
});

test("a stem grounded in the source is not stem-flagged (D-008)", () => {
    const v = verifyExamSource(
        [{ stem: "光合成とは何か。", choices: ["呼吸", "糖を作る反応"], answer: "B" }],
        SOURCE,
    );
    assert.deepEqual(v.stem_flagged, []);
});
