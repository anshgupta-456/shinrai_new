/**
 * conversation_citations.test.mts — the email hallucination guard.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Every decision / open question / next action the model produces must cite the
 * message numbers that support it. These tests pin the rule that turns that from
 * a prompt request into an enforced contract: a claim citing a message which does
 * not exist is DROPPED, not shown. Confident invented citations are the exact
 * failure mode an enterprise cannot tolerate, so it is tested directly rather
 * than only observed through a live model call.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { parseClaims, resolveEvidence } from "../../src/lib/google/conversation.ts";

const MESSAGES = [{ message_id: "m1" }, { message_id: "m2" }, { message_id: "m3" }];

function counter() {
    return { count: 0 };
}

// ── resolveEvidence ─────────────────────────────────────────────────────────

test("resolves in-range 1-based citations to real message ids", () => {
    assert.deepEqual(resolveEvidence([1, 3], MESSAGES), { ids: ["m1", "m3"], ns: [1, 3] });
});

test("rejects an out-of-range citation — the invented-[7] case", () => {
    assert.equal(resolveEvidence([7], MESSAGES), null);
});

test("keeps the valid part of a partially invented citation list", () => {
    assert.deepEqual(resolveEvidence([2, 99], MESSAGES), { ids: ["m2"], ns: [2] });
});

test("rejects zero and negative indices (off-by-one and nonsense)", () => {
    assert.equal(resolveEvidence([0], MESSAGES), null);
    assert.equal(resolveEvidence([-1], MESSAGES), null);
});

test("accepts numeric strings — models emit \"2\" as often as 2", () => {
    assert.deepEqual(resolveEvidence(["2"], MESSAGES), { ids: ["m2"], ns: [2] });
});

test("de-duplicates repeated citations", () => {
    assert.deepEqual(resolveEvidence([2, 2, 2], MESSAGES), { ids: ["m2"], ns: [2] });
});

test("rejects a missing, empty, or non-array evidence field", () => {
    assert.equal(resolveEvidence(undefined, MESSAGES), null);
    assert.equal(resolveEvidence([], MESSAGES), null);
    assert.equal(resolveEvidence("1,2", MESSAGES), null);
    assert.equal(resolveEvidence({ n: 1 }, MESSAGES), null);
});

// ── parseClaims ─────────────────────────────────────────────────────────────

test("a well-cited claim survives and carries both ids and display numbers", () => {
    const dropped = counter();
    const out = parseClaims(
        [{ text: "Vendor agreed to 30-day terms", evidence: [2] }],
        MESSAGES,
        dropped,
    );
    assert.equal(out.length, 1);
    assert.deepEqual(out[0]?.evidence, ["m2"]);
    assert.deepEqual(out[0]?.evidence_n, [2]);
    assert.equal(dropped.count, 0);
});

test("an UNCITED claim is dropped and counted, never returned", () => {
    const dropped = counter();
    const out = parseClaims([{ text: "Budget approved at 5,000,000 JPY" }], MESSAGES, dropped);
    assert.deepEqual(out, []);
    assert.equal(dropped.count, 1);
});

test("a claim citing a message that does not exist is dropped", () => {
    const dropped = counter();
    const out = parseClaims(
        [{ text: "Legal signed off on Friday", evidence: [9] }],
        MESSAGES,
        dropped,
    );
    assert.deepEqual(out, []);
    assert.equal(dropped.count, 1);
});

test("good and bad claims in one response are separated, not discarded together", () => {
    const dropped = counter();
    const out = parseClaims(
        [
            { text: "Real decision", evidence: [1] },
            { text: "Invented decision", evidence: [42] },
            { text: "Another real one", evidence: [3] },
        ],
        MESSAGES,
        dropped,
    );
    assert.deepEqual(out.map((c) => c.text), ["Real decision", "Another real one"]);
    assert.equal(dropped.count, 1);
});

test("empty text is skipped without inflating the dropped count", () => {
    const dropped = counter();
    assert.deepEqual(parseClaims([{ text: "   ", evidence: [1] }], MESSAGES, dropped), []);
    assert.equal(dropped.count, 0);
});

test("a non-array response yields no claims and never throws", () => {
    const dropped = counter();
    assert.deepEqual(parseClaims(null, MESSAGES, dropped), []);
    assert.deepEqual(parseClaims("decisions were made", MESSAGES, dropped), []);
    assert.deepEqual(parseClaims([null, 5, "x"], MESSAGES, dropped), []);
});

test("claim text is capped so a runaway generation cannot blow up the payload", () => {
    const dropped = counter();
    const out = parseClaims([{ text: "x".repeat(5000), evidence: [1] }], MESSAGES, dropped);
    assert.equal(out[0]?.text.length, 400);
});

test("the claim list is capped at 12 items", () => {
    const dropped = counter();
    const many = Array.from({ length: 30 }, (_, i) => ({ text: `d${i}`, evidence: [1] }));
    assert.equal(parseClaims(many, MESSAGES, dropped).length, 12);
});
