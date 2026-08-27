/**
 * examConsistency.test.mts — exam N-draft aggregation (E2.3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The deterministic pass (examPaper.ts) proves a key points at SOMETHING. This
 * one is about a key that points at the WRONG something — the defect that
 * survives a read-through and reaches a class.
 *
 * Two properties carry the weight, and neither is "the happy path works":
 *
 *   1. SELECTION IS CONSERVATIVE. A free-text question, or one whose key
 *      already fails deterministically, must be COUNTED AS SKIPPED and never
 *      cross-checked. Comparing a written answer to a recorded one by string
 *      match would raise false alarms, and a check that is sometimes wrong is
 *      worse than an honest gap (the examPaper.ts rule).
 *   2. ABSTENTION IS NOT AGREEMENT. Passes that fail, split three ways, or
 *      answer "?" must NOT produce "no problems found". A green light on this
 *      surface means "safe to give to a class"; it has to be earned.
 *
 * The model call itself is not exercised here — `aggregate` is pure by design
 * precisely so the decision logic is testable without a genius. The read → mint
 * → evidence seam is `grading-turn.smoke.mjs` (D-005). A live genius turn still
 * needs the WS (`ws-capability-verify`).
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    aggregate,
    applyIndependentChecker,
    selectCheckable,
    type Checkable,
} from "../../src/lib/examConsistency.ts";

/** Build the pass-result shape `aggregate` consumes: paper index → letter. */
const pass = (votes: Record<number, string>): Map<number, string> =>
    new Map(Object.entries(votes).map(([k, v]) => [Number(k), v]));

const NONE = { free_text: 0, no_keyed_choice: 0, over_cap: 0 };

// ── selection ───────────────────────────────────────────────────────────────

test("multiple-choice questions with a resolvable key are checkable", () => {
    const s = selectCheckable([
        { stem: "光合成とは何か。", choices: ["呼吸", "糖の生成"], answer: "B" },
        { stem: "Pick one", choices: ["alpha", "beta"], answer: "alpha" },
    ]);
    assert.equal(s.checkable.length, 2);
    // The keyed letter is resolved through the SHARED reading law, so every
    // form the cockpit highlights resolves the same way here.
    assert.deepEqual(s.checkable.map((c) => c.keyedLetter), ["B", "A"]);
    assert.deepEqual(s.checkable.map((c) => c.index), [1, 2]);
});

test("free-text questions are skipped and COUNTED, not silently dropped", () => {
    const s = selectCheckable([
        { stem: "2x + 1 = 7. Solve for x.", answer: "3" },
        { stem: "Discuss.", choices: ["only one"], answer: "only one" },
        { stem: "Pick one", choices: ["alpha", "beta"], answer: "A" },
    ]);
    assert.equal(s.checkable.length, 1);
    assert.equal(s.skipped_free_text, 2, "a lone choice is not a multiple-choice question");
    assert.equal(s.skipped_no_keyed_choice, 0);
});

test("a key the deterministic pass already flags is not re-judged here", () => {
    const s = selectCheckable([
        { stem: "Pick one", choices: ["alpha", "beta"], answer: "gamma" }, // answer_not_in_choices
        { stem: "Pick one", choices: ["alpha", "beta"] }, // no_answer
    ]);
    assert.equal(s.checkable.length, 0);
    assert.equal(s.skipped_no_keyed_choice, 2);
});

test("the cap is reported, so a long paper cannot read as fully checked", () => {
    const many = Array.from({ length: 25 }, (_, i) => ({
        stem: `Q${i}`,
        choices: ["alpha", "beta"],
        answer: "A",
    }));
    const s = selectCheckable(many);
    assert.equal(s.checkable.length, 20);
    assert.equal(s.skipped_over_cap, 5);
    // Indices stay 1-based positions ON THE PAPER, so a flag points at the
    // question the teacher is looking at.
    assert.equal(s.checkable[19]?.index, 20);
});

// ── aggregation ─────────────────────────────────────────────────────────────

const item = (index: number, keyedLetter: string): Checkable => ({
    index,
    q: { stem: `Q${index}`, choices: ["alpha", "beta", "gamma"], answer: keyedLetter },
    choices: ["alpha", "beta", "gamma"],
    keyedLetter,
});

test("unanimous agreement with the key raises nothing", () => {
    const v = aggregate(
        [item(1, "B")],
        [pass({ 1: "B" }), pass({ 1: "B" }), pass({ 1: "B" })],
        NONE,
    );
    assert.deepEqual(v.disputed, []);
    assert.deepEqual(v.unstable, []);
    assert.equal(v.checked, 1);
    assert.equal(v.passes, 3);
});

test("a majority against the key is disputed, and says what it thinks instead", () => {
    const v = aggregate(
        [item(1, "B")],
        [pass({ 1: "C" }), pass({ 1: "C" }), pass({ 1: "B" })],
        NONE,
    );
    assert.deepEqual(v.disputed, [{ index: 1, keyed: "B", model: "C", votes: 2 }]);
    assert.deepEqual(v.unstable, []);
});

test("a three-way split is UNSTABLE, never a claim that the key is wrong", () => {
    const v = aggregate(
        [item(1, "B")],
        [pass({ 1: "A" }), pass({ 1: "B" }), pass({ 1: "C" })],
        NONE,
    );
    assert.deepEqual(v.disputed, [], "no majority ⇒ no accusation against the key");
    assert.deepEqual(v.unstable, [1]);
});

test("one dissenting pass out of three does not dispute the key", () => {
    const v = aggregate(
        [item(1, "B")],
        [pass({ 1: "B" }), pass({ 1: "B" }), pass({ 1: "A" })],
        NONE,
    );
    assert.deepEqual(v.disputed, []);
    assert.deepEqual(v.unstable, []);
});

test("a single surviving pass cannot carry a majority on its own", () => {
    // Two passes failed (empty maps). One vote is an opinion, not a majority —
    // requiring 2 keeps a single flaky sample from accusing a correct key.
    const v = aggregate([item(1, "B")], [pass({ 1: "C" }), pass({}), pass({})], NONE);
    assert.deepEqual(v.disputed, []);
    assert.deepEqual(v.unstable, [1]);
    assert.equal(v.passes, 1, "pass count reports how much evidence there actually was");
});

test("a question no pass answered is neither disputed nor clean", () => {
    // "?" and prose are dropped at parse time, so an unanswerable question
    // arrives here as no votes at all. It must not silently count as agreeing.
    const v = aggregate([item(1, "B"), item(2, "A")], [pass({ 2: "A" }), pass({ 2: "A" })], NONE);
    assert.deepEqual(v.disputed, []);
    assert.deepEqual(v.unstable, [], "no votes is not a disagreement either");
    assert.equal(v.checked, 2);
});

test("each question is judged on its own votes", () => {
    const v = aggregate(
        [item(1, "A"), item(2, "B"), item(3, "C")],
        [
            pass({ 1: "A", 2: "C", 3: "A" }),
            pass({ 1: "A", 2: "C", 3: "B" }),
            pass({ 1: "A", 2: "B", 3: "C" }),
        ],
        NONE,
    );
    assert.deepEqual(v.disputed, [{ index: 2, keyed: "B", model: "C", votes: 2 }]);
    assert.deepEqual(v.unstable, [3]);
});

test("skip counts survive into the verdict the teacher sees", () => {
    const v = aggregate([item(1, "A")], [pass({ 1: "A" }), pass({ 1: "A" })], {
        free_text: 3,
        no_keyed_choice: 1,
        over_cap: 7,
    });
    assert.equal(v.skipped_free_text, 3);
    assert.equal(v.skipped_no_keyed_choice, 1);
    assert.equal(v.skipped_over_cap, 7);
    assert.equal(v.checked, 1);
});

test("an independent fast-lane vote against the key is flagged separately (D-009)", () => {
    const base = aggregate(
        [item(1, "B")],
        [pass({ 1: "B" }), pass({ 1: "B" }), pass({ 1: "B" })],
        NONE,
    );
    const v = applyIndependentChecker([item(1, "B")], base, pass({ 1: "A" }));
    assert.deepEqual(v.disputed, [], "genius majority is unchanged");
    assert.equal(v.independent_checked, 1);
    assert.deepEqual(v.independent_disputed, [{ index: 1, keyed: "B", model: "A" }]);
});

test("independent checker agreement with the key adds no dispute (D-009)", () => {
    const base = aggregate(
        [item(1, "B")],
        [pass({ 1: "B" }), pass({ 1: "B" }), pass({ 1: "B" })],
        NONE,
    );
    const v = applyIndependentChecker([item(1, "B")], base, pass({ 1: "B" }));
    assert.deepEqual(v.independent_disputed, []);
    assert.equal(v.independent_checked, 1);
});
