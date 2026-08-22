/**
 * htmlTableToMarkdown.test.mts — the vision lane's HTML must never reach the index.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Unlimited-OCR returns tabular layout as real <table><tr><td> HTML. Indexed raw
 * it reaches Files as tag soup and fills the embedding with `td`/`tr` tokens.
 * These pin the flatten: structure kept, markup gone, content never dropped.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { htmlTablesToMarkdown } from "../../src/lib/htmlTableToMarkdown.ts";

// verbatim from the live parse of a screenshot (2026-08-22)
const LIVE = `ENSEMBLE TEST (5 members, held-out 30%)
-- binary (guess y/n) --
<table><tr><td></td><td>precision</td><td>recall</td><td>f1-score</td><td>support</td></tr><tr><td>0</td><td>0.608</td><td>0.932</td><td>0.736</td><td>103</td></tr><tr><td>1</td><td>0.632</td><td>0.162</td><td>0.258</td><td>74</td></tr></table>`;

test("a live vision table becomes a markdown table with no markup left", () => {
    const out = htmlTablesToMarkdown(LIVE);
    assert.ok(!/<t[dhr]\b|<table\b/i.test(out), "no table markup may survive");
    // the leading empty corner cell keeps its padding, so columns line up
    assert.ok(out.includes("|  | precision | recall | f1-score | support |"));
    assert.ok(out.includes("| --- | --- | --- | --- | --- |"));
    assert.ok(out.includes("| 0 | 0.608 | 0.932 | 0.736 | 103 |"));
    // prose around the table is untouched
    assert.ok(out.startsWith("ENSEMBLE TEST (5 members, held-out 30%)"));
});

test("every number survives the conversion", () => {
    const out = htmlTablesToMarkdown(LIVE);
    for (const n of ["0.608", "0.932", "0.736", "103", "0.632", "0.162", "0.258", "74"]) {
        assert.ok(out.includes(n), `lost ${n}`);
    }
});

test("text with no table is returned untouched", () => {
    const plain = "just prose\n\nwith paragraphs";
    assert.equal(htmlTablesToMarkdown(plain), plain);
});

test("angle brackets that are not tables are preserved", () => {
    // a document may legitimately contain code or generics — never eat that
    const src = "use Map<string, number> when x < y and y > z";
    assert.equal(htmlTablesToMarkdown(src), src);
});

test("th header cells are treated as a header row", () => {
    const out = htmlTablesToMarkdown(
        "<table><tr><th>name</th><th>qty</th></tr><tr><td>bolt</td><td>12</td></tr></table>",
    );
    assert.ok(out.includes("| name | qty |"));
    assert.ok(out.includes("| bolt | 12 |"));
});

test("ragged rows are padded so columns keep aligning", () => {
    const out = htmlTablesToMarkdown(
        "<table><tr><td>a</td><td>b</td><td>c</td></tr><tr><td>1</td></tr></table>",
    );
    assert.ok(out.includes("| 1 |  |  |"), out);
});

test("entities are decoded and pipes escaped", () => {
    const out = htmlTablesToMarkdown(
        "<table><tr><td>a &amp; b</td><td>x &lt; y</td><td>p|q</td></tr></table>",
    );
    assert.ok(out.includes("a & b"));
    assert.ok(out.includes("x < y"));
    assert.ok(out.includes("p\\|q"), "an in-cell pipe must not break the table");
});

test("nested markup inside a cell is flattened, not dropped", () => {
    const out = htmlTablesToMarkdown("<table><tr><td><b>bold</b> text</td></tr></table>");
    assert.ok(out.includes("bold text"));
});

test("a table with no parsable rows keeps its words", () => {
    const out = htmlTablesToMarkdown("<table>stray text with no rows</table>");
    assert.ok(out.includes("stray text with no rows"));
    assert.ok(!/<table/i.test(out));
});

test("an unclosed table leaves no structural tags behind", () => {
    const out = htmlTablesToMarkdown("before <table><tr><td>x</td></tr> after");
    assert.ok(!/<t[dhr]\b|<table\b/i.test(out), out);
    assert.ok(out.includes("x"));
    assert.ok(out.includes("before") && out.includes("after"));
});

test("multiple tables in one page all convert", () => {
    const out = htmlTablesToMarkdown(
        "<table><tr><td>a</td></tr></table> mid <table><tr><td>b</td></tr></table>",
    );
    assert.ok(!/<table/i.test(out));
    assert.ok(out.includes("| a |") && out.includes("| b |") && out.includes("mid"));
});
