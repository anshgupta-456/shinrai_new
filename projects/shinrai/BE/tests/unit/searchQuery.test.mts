/**
 * searchQuery.test.mts — the alternatives in an inbox search.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import test from "node:test";

import { MAX_ALTERNATIVES, searchAlternatives } from "../../src/lib/searchQuery.ts";

test("a model's alternatives are searched one by one, each as written", () => {
    // The query a project chat sent on 2026-11-26.
    assert.deepEqual(searchAlternatives("not selected | not shortlisted | didn't move forward | no longer considering"), [
        "not selected",
        "not shortlisted",
        "didn't move forward",
        "no longer considering",
    ]);
    assert.deepEqual(searchAlternatives('"offer letter" OR "job offer"'), ["offer letter", "job offer"]);
    assert.deepEqual(searchAlternatives("rejected|unfortunately"), ["rejected", "unfortunately"]);
});

test("a query without alternatives is unchanged; empty, short and repeated parts are dropped", () => {
    assert.deepEqual(searchAlternatives("  interview invitation "), ["interview invitation"]);
    assert.deepEqual(searchAlternatives("HDFC Bank"), ["HDFC Bank"], "words alone are one text, as before");
    assert.deepEqual(searchAlternatives("Oregon offer"), ["Oregon offer"], "OR inside a word is not an alternative");
    assert.deepEqual(searchAlternatives("FORM 16 | ORACLE"), ["FORM 16", "ORACLE"], "nor in capitals");
    assert.deepEqual(searchAlternatives("a | Lyzr | lyzr | "), ["Lyzr"]);
    assert.deepEqual(searchAlternatives("x"), ["x"], "a short query on its own is still searched");
    assert.deepEqual(searchAlternatives(""), []);
    assert.equal(searchAlternatives("a1 | b2 | c3 | d4 | e5 | f6 | g7 | h8").length, MAX_ALTERNATIVES);
});
