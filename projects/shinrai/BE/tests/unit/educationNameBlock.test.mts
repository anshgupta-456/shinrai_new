/**
 * educationNameBlock.test.mts — photographed-sheet name → roster propose (D-001).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The teacher still binds. This only extracts a labeled name block from OCR
 * text and proposes roster matches. A guess from the essay body, a filename,
 * or an auto-bind would be the failure.
 */
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { extractNameBlock, proposeFromSheetText } from "../../src/lib/educationDomain.ts";
import { openDbAt } from "../../src/db/shinraiDb.ts";

delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;

test("氏名： in the header is the name, not a later essay sentence", () => {
    const text = [
        "中間テスト",
        "氏名：山田太郎",
        "クラス：3-A",
        "",
        "Q1. 光合成とは何か。",
        "解答: 植物が光を使って養分を作る過程である。",
    ].join("\n");
    assert.equal(extractNameBlock(text), "山田太郎");
});

test("名前 / Name / なまえ labels work; fullwidth colon and spaces fold later", () => {
    assert.equal(extractNameBlock("名前: 佐藤 花子\nQ1"), "佐藤 花子");
    assert.equal(extractNameBlock("Name：Yamada Taro\nQ1"), "Yamada Taro");
    assert.equal(extractNameBlock("なまえ：やまだたろう\nQ1"), "やまだたろう");
});

test("氏名 glued to the name (OCR dropped the colon) still extracts", () => {
    assert.equal(extractNameBlock("氏名山田太郎\n1. 光合成"), "山田太郎");
});

test("an essay that merely mentions 氏名 is not a name block", () => {
    const text = [
        "Q1. 戸籍の氏名とは何か。",
        "解答: 氏名は身分を示すものである。",
    ].join("\n");
    assert.equal(extractNameBlock(text), null);
});

test("a filename-like first line is not a name", () => {
    assert.equal(extractNameBlock("full-marks-student.txt\nQ1. 光合成"), null);
});

test("empty / unlabeled sheets yield no hint", () => {
    assert.equal(extractNameBlock(""), null);
    assert.equal(extractNameBlock("Q1. 5 + 5 =\n10"), null);
});

test("propose from the sheet never writes student_id", () => {
    const db = openDbAt(join(mkdtempSync(join(tmpdir(), "shinrai-nameblk-")), "edu.db"));
    const edu = db.open("t1", "education");
    edu.importRosterCsv("氏名,クラス\n山田太郎,3-A\n佐藤花子,3-A\n");
    const g = edu.insertGrade({ submission_id: "file_photo", score: "0", items: [] });
    const out = proposeFromSheetText(edu, "氏名：山田太郎\nQ1. 光合成");
    assert.equal(out.name_hint, "山田太郎");
    assert.equal(out.students[0]?.roster_name, "山田太郎");
    assert.equal(edu.getGrade(g.grade_id)?.student_id, "");
    db.close();
});

test("no labeled name → empty propose, still no bind", () => {
    const db = openDbAt(join(mkdtempSync(join(tmpdir(), "shinrai-nameblk-")), "edu.db"));
    const edu = db.open("t1", "education");
    edu.insertStudent({ roster_name: "山田太郎" });
    const out = proposeFromSheetText(edu, "Q1. 光合成とは何か。\n解答: 光");
    assert.equal(out.name_hint, null);
    assert.deepEqual(out.students, []);
    db.close();
});
