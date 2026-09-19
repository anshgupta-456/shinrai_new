/**
 * educationRoster.test.mts — 名簿 CSV parse (E3.2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { parseRosterCsv } from "../../src/lib/educationDomain.ts";

test("parses JA 名簿 headers including BOM", () => {
    const rows = parseRosterCsv("\uFEFF氏名,出席番号,クラス,ふりがな\n山田 太郎,12,3年A組,やまだたろう\n");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].roster_name, "山田 太郎");
    assert.equal(rows[0].student_number, "12");
    assert.equal(rows[0].class_name, "3年A組");
    assert.equal(rows[0].kana, "やまだたろう");
});

test("English headers also work; empty name rows are dropped", () => {
    const rows = parseRosterCsv("name,class,no\nAda,B,1\n,,\nBob,B,2\n");
    assert.deepEqual(
        rows.map((r) => r.roster_name),
        ["Ada", "Bob"],
    );
});

test("quoted commas survive", () => {
    const rows = parseRosterCsv('氏名,クラス\n"山田, 太郎",3-A\n');
    assert.equal(rows[0].roster_name, "山田, 太郎");
});

test("missing name column fails closed", () => {
    assert.throws(() => parseRosterCsv("クラス,番号\nA,1\n"), /name column/);
});
