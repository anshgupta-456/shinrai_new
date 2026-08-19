/**
 * actions_hallucination.test.mts — the fence around the model (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The Action layer permits inference in exactly one place, and this is the guard
 * that makes it safe: a model-proposed Action must quote a span that LITERALLY
 * occurs in the source. The quote is verified against the source text rather
 * than trusted, so a fabricated task with a convincing justification cannot
 * survive — its justification is the thing being checked.
 *
 * Together with actions_extract.test.mts (`needsReasoning` stays false for
 * anything deterministic), these pin the milestone's two anti-fabrication rules:
 * the model is rarely consulted, and it is never believed on its own word.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { quoteOccursIn } from "../../src/lib/actions/reasoning.ts";

const SOURCE =
    "The deployment should happen after legal signs off on the updated terms " +
    "and once QA confirms the regression tests have passed on the release branch.";

test("a verbatim span from the source is accepted", () => {
    assert.equal(
        quoteOccursIn("after legal signs off on the updated terms", SOURCE),
        "after legal signs off on the updated terms",
    );
});

test("an INVENTED quote is rejected — the core guard", () => {
    // Plausible, on-topic, and completely absent from the source.
    assert.equal(quoteOccursIn("legal must approve the budget by Friday", SOURCE), null);
});

test("a PARAPHRASE is rejected, however faithful", () => {
    // "Verbatim" is the contract precisely because paraphrase is where drift hides.
    assert.equal(quoteOccursIn("deploy once legal and QA are both done", SOURCE), null);
});

test("whitespace and case differences do not defeat a genuine quote", () => {
    assert.equal(
        quoteOccursIn("AFTER   legal\n signs off", SOURCE),
        "AFTER legal signs off",
    );
});

test("a too-short quote is rejected — it would prove nothing", () => {
    // "the" occurs in almost any text; accepting it would make the guard a no-op.
    assert.equal(quoteOccursIn("the", SOURCE), null);
    assert.equal(quoteOccursIn("QA", SOURCE), null);
});

test("a non-string quote is rejected", () => {
    assert.equal(quoteOccursIn(undefined, SOURCE), null);
    assert.equal(quoteOccursIn(null, SOURCE), null);
    assert.equal(quoteOccursIn(42, SOURCE), null);
    assert.equal(quoteOccursIn({ text: "after legal signs off" }, SOURCE), null);
});

test("nothing can be quoted from an empty source", () => {
    assert.equal(quoteOccursIn("after legal signs off", ""), null);
});

test("an accepted quote is capped so a runaway generation cannot bloat the Action", () => {
    const long = "y".repeat(4000);
    const accepted = quoteOccursIn(long, `prefix ${long} suffix`);
    assert.ok(accepted);
    assert.ok(accepted!.length <= 300, `quote not capped: ${accepted!.length}`);
});

test("a quote that only PARTIALLY overlaps the source is rejected", () => {
    // Half-real is the most dangerous shape: it reads as grounded but is not.
    assert.equal(
        quoteOccursIn("after legal signs off and the CFO approves the spend", SOURCE),
        null,
    );
});
