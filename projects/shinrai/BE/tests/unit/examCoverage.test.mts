/**
 * examCoverage.test.mts — §5.2 coverage matrix: untested sections, honestly.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The contract pinned here: a document with NO section rows is `no_sections`
 * (an unstructured source is a measurement gap, never "fully covered"), the
 * denominator is the syllabus depth (level ≤ 2, falling back to all), and a
 * question that matches nothing is surfaced — off-syllabus is a look-here
 * signal for the teacher, not a silent drop.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { computeExamCoverage } from "../../src/lib/examCoverage.ts";

const SECTIONS = [
    { section_path: "第1章 光合成", level: 1, text: "光合成は植物が光エネルギーを使って糖を作る反応である。" },
    { section_path: "第1章 光合成 › 仕組み", level: 2, text: "葉緑体で二酸化炭素と水から糖が合成される。" },
    { section_path: "第2章 呼吸", level: 2, text: "呼吸はミトコンドリアで糖を分解しエネルギーを得る反応である。" },
    { section_path: "第3章 蒸散", level: 2, text: "蒸散は気孔から水蒸気が出る現象である。" },
    // level-3 rows are structure, not syllabus — excluded from the denominator.
    { section_path: "第3章 蒸散 › 補足 › 実験", level: 3, text: "実験手順の詳細。" },
];

test("covered vs untested sections, with the gap list by path", () => {
    const v = computeExamCoverage(
        [
            { stem: "光合成とは何か。", answer: "植物が光エネルギーを使って糖を作る反応" },
            { stem: "呼吸はどこで行われるか。", choices: ["ミトコンドリア", "葉緑体", "核", "液胞"], answer: "A" },
        ],
        SECTIONS,
    );
    assert.equal(v.state, "gaps");
    assert.equal(v.sections_total, 4); // level ≤ 2 only
    // 第1章 + 第2章 covered. SUBSECTION granularity is real: 仕組み (葉緑体…)
    // is its own untested row — no question touches its content, and the whole
    // point of the matrix is that the chapter heading matching does not paper
    // over an untested subsection. 第3章 蒸散 untested too.
    assert.equal(v.sections_covered, 2);
    assert.deepEqual(v.uncovered, ["第1章 光合成 › 仕組み", "第3章 蒸散"]);
    assert.equal(v.uncovered_truncated, false);
    assert.deepEqual(v.unattributed_questions, []);
});

test("full coverage → ok; off-syllabus question is surfaced, not dropped", () => {
    const v = computeExamCoverage(
        [
            { stem: "光合成とは何か。", answer: "糖を作る反応" },
            { stem: "葉緑体では何から糖が合成されるか。", answer: "二酸化炭素と水" },
            { stem: "呼吸はどこで行われるか。", answer: "ミトコンドリア" },
            { stem: "蒸散とは何か。", answer: "気孔から水蒸気が出る現象" },
            { stem: "フランス革命の意義を述べよ。", answer: "市民革命" }, // not in this source
        ],
        SECTIONS,
    );
    assert.equal(v.state, "ok");
    assert.equal(v.sections_covered, 4);
    assert.deepEqual(v.unattributed_questions, [5]);
});

test("no section rows → no_sections, NEVER a coverage claim", () => {
    const v = computeExamCoverage([{ stem: "q", answer: "a" }], []);
    assert.equal(v.state, "no_sections");
    assert.equal(v.sections_total, 0);
});

test("empty-text sections are unusable; all-deep trees fall back to all levels", () => {
    // Only level-3 rows exist → the fallback judges over them instead of
    // reporting a vacuous zero-denominator "ok".
    const v = computeExamCoverage(
        [{ stem: "実験手順を述べよ。", answer: "実験手順の詳細" }],
        [
            { section_path: "深い節", level: 3, text: "実験手順の詳細。" },
            { section_path: "空の節", level: 1, text: "   " },
        ],
    );
    assert.equal(v.sections_total, 1);
    assert.equal(v.state, "ok");
});

test("the uncovered list is capped, and the cap is declared", () => {
    const many = Array.from({ length: 20 }, (_, i) => ({
        section_path: `章${i + 1}`,
        level: 1,
        text: `内容${i + 1}に固有の語句テキスト`,
    }));
    const v = computeExamCoverage([{ stem: "無関係の問い", answer: "該当なし" }], many);
    assert.equal(v.state, "gaps");
    assert.equal(v.uncovered.length, 12);
    assert.equal(v.uncovered_truncated, true);
});
