// Exam answerability over a source longer than one call.
//
// The pass used to clip the source at 16,000 characters. A teacher's source is often a whole chapter (tens of thousands
// of characters); a question drawn from anything past the clip came back "not derivable from the source" and was flagged
// to the teacher as a defect in their exam — a false alarm that reads like a real finding. The source is now read in
// overlapping windows with the same question set, and a question is "not inferable" only when NO window can derive it.
//
// Run: node --experimental-strip-types --test tests/unit/examAnswerabilityWindows.test.mts

import assert from "node:assert/strict";
import test from "node:test";

import { selectCheckable } from "../../src/lib/examConsistency.ts";
import {
    ANSWERABILITY_MAX_WINDOWS,
    mergeWindowReplies,
    planSourceWindows,
    runAnswerabilityPass,
} from "../../src/lib/examAnswerability.ts";

const CLIP = 16_000;
const QUESTIONS = [
    { stem: "光合成を行う細胞小器官は？", choices: ["葉緑体", "ミトコンドリア", "核", "液胞"], answer: "A" },
    { stem: "水の化学式は？", choices: ["H2O", "CO2", "O2", "N2"], answer: "A" },
    { stem: "The powerhouse of the cell?", choices: ["Nucleus", "Mitochondria", "Ribosome", "Golgi"], answer: "B" },
];
const { checkable, ...skipped } = selectCheckable(QUESTIONS);

/** `lines` lines of ordinary text, ~80 chars each, so windows have newlines to break on. */
const filler = (lines: number, tag = "x") => Array.from({ length: lines }, (_, i) => `${tag} line ${i}: the lesson goes on about something else entirely.`).join("\n");

test("a source that fits one call is one window, untouched", () => {
    const plan = planSourceWindows(filler(100));
    assert.equal(plan.windows.length, 1);
    assert.equal(plan.windows[0], filler(100));
    assert.equal(plan.covered, filler(100).length);
});

test("a long source is cut into windows that overlap, each within the clip, and together cover all of it", () => {
    const text = filler(1500); // ~ 80k characters
    const plan = planSourceWindows(text);
    assert.ok(plan.windows.length >= 5 && plan.windows.length <= ANSWERABILITY_MAX_WINDOWS);
    for (const w of plan.windows) assert.ok(w.length <= CLIP, `window of ${w.length}`);
    assert.equal(plan.covered, text.length, "the whole source was covered");
    assert.ok(plan.windows[0]!.startsWith("x line 0:") && plan.windows[plan.windows.length - 1]!.endsWith("entirely."), "first and last text are in");
    // every line is whole in at least one window (a question's evidence is never cut in half by every window)
    for (const i of [0, 137, 400, 777, 1100, 1499]) {
        const line = `x line ${i}: the lesson goes on about something else entirely.`;
        assert.ok(plan.windows.some((w) => w.includes(line)), `line ${i} is whole in some window`);
    }
});

test("windows break on line ends, not mid-sentence, when a break is near", () => {
    const plan = planSourceWindows(filler(1500));
    for (const w of plan.windows.slice(0, -1)) assert.ok(w.endsWith("entirely."), "a window ends at the end of a line");
});

test("a source beyond the window budget is checked as far as the budget goes — and says so", () => {
    const text = filler(6000); // ~ 330k characters
    const plan = planSourceWindows(text);
    assert.equal(plan.windows.length, ANSWERABILITY_MAX_WINDOWS);
    assert.ok(plan.covered < text.length, "not everything was covered");
    assert.ok(plan.covered > CLIP * (ANSWERABILITY_MAX_WINDOWS - 2));
});

test("evidence that straddles a cut in unbroken text is whole in the next window (the overlap)", () => {
    const token = "EVIDENCE-STRADDLE-THE-CUT";
    // The token sits across character 16,000, exactly where the first window ends.
    const text = "y".repeat(15_990) + token + "y".repeat(40_000);
    const plan = planSourceWindows(text);
    assert.ok(plan.windows.some((w) => w.includes(token)), "some window holds the evidence whole");
});

test("one long unbroken run of text still advances (no endless loop)", () => {
    const plan = planSourceWindows("y".repeat(50_000));
    assert.ok(plan.windows.length >= 3);
    for (const w of plan.windows) assert.ok(w.length <= CLIP);
});

const A = { derivable: true, choice: "A" };
const B = { derivable: true, choice: "B" };
const NO = { derivable: false, choice: null };

test("merge: derivable in ANY window beats 'not derivable' in the others", () => {
    const merged = mergeWindowReplies(checkable, [new Map([[1, NO]]), new Map([[1, A]]), new Map([[1, NO]])]);
    assert.deepEqual(merged.get(1), { derivable: true, choice: "A" });
});

test("merge: not derivable only when EVERY window answered 'not derivable'", () => {
    assert.deepEqual(mergeWindowReplies(checkable, [new Map([[1, NO]]), new Map([[1, NO]])]).get(1), { derivable: false, choice: null });
    // a window that failed (null) or skipped the row is not evidence: no verdict for that question
    assert.equal(mergeWindowReplies(checkable, [new Map([[1, NO]]), null]).has(1), false);
    assert.equal(mergeWindowReplies(checkable, [new Map([[1, NO]]), new Map([[2, A]])]).has(1), false);
});

test("merge: the keyed letter wins when any window supports it; otherwise the commonest other letter is the disagreement", () => {
    // question 1 is keyed A; question 3 is keyed B
    assert.deepEqual(mergeWindowReplies(checkable, [new Map([[1, B]]), new Map([[1, A]])]).get(1), { derivable: true, choice: "A" });
    const C = { derivable: true, choice: "C" };
    assert.deepEqual(mergeWindowReplies(checkable, [new Map([[1, C]]), new Map([[1, C]]), new Map([[1, B]])]).get(1), { derivable: true, choice: "C" });
    // Question 3 is keyed B. One window chose B, two chose A (commoner, and first alphabetically): the key is supported
    // somewhere, so it is not called a disagreement.
    assert.deepEqual(mergeWindowReplies(checkable, [new Map([[3, A]]), new Map([[3, A]]), new Map([[3, B]])]).get(3), { derivable: true, choice: "B" });
});

test("merge over a single window is exactly the old behaviour", () => {
    const one = new Map<number, { derivable: boolean; choice: string | null }>([[1, A], [2, NO]]);
    const merged = mergeWindowReplies(checkable, [one]);
    assert.deepEqual(merged.get(1), A);
    assert.deepEqual(merged.get(2), NO);
    assert.equal(merged.has(3), false);
});

/** A faithful stand-in for the model: it answers a question as derivable only if the window holds that question's evidence. */
function windowedModel(evidence: Record<number, { token: string; letter: string }>, calls: string[] = []) {
    return async (msgs: Array<{ content: string }>): Promise<string> => {
        const prompt = msgs[0]!.content;
        calls.push(prompt);
        const answers = checkable.map((_, i) => {
            const e = evidence[i + 1];
            return e && prompt.includes(e.token) ? { n: i + 1, derivable: true, choice: e.letter } : { n: i + 1, derivable: false };
        });
        return JSON.stringify({ answers });
    };
}

test("end to end: evidence at the START, MIDDLE and END of an 80,000-character source — nothing is flagged", async () => {
    const lines = filler(1500).split("\n");
    lines[3] = "EVIDENCE-ONE: the organelle that performs photosynthesis is the chloroplast.";
    lines[750] = "EVIDENCE-TWO: the chemical formula of water is H2O.";
    lines[1497] = "EVIDENCE-THREE: the mitochondria is the powerhouse of the cell.";
    const source = lines.join("\n");
    const calls: string[] = [];
    const verdict = await runAnswerabilityPass({
        checkable,
        skipped,
        sourceText: source,
        ask: windowedModel({ 1: { token: "EVIDENCE-ONE", letter: "A" }, 2: { token: "EVIDENCE-TWO", letter: "A" }, 3: { token: "EVIDENCE-THREE", letter: "B" } }, calls),
    });
    assert.ok(verdict);
    assert.equal(verdict.state, "ok", JSON.stringify(verdict.flagged));
    assert.equal(verdict.verified, 3);
    assert.ok(calls.length >= 5, "the source was read in windows");
    assert.equal(verdict.source_partial, false);
    assert.equal(verdict.source_chars, source.length);
});

test("end to end: a question the source really cannot answer is still flagged, and a wrong key is still caught", async () => {
    const lines = filler(1500).split("\n");
    lines[1400] = "EVIDENCE-ONE: the organelle that performs photosynthesis is the chloroplast.";
    lines[10] = "EVIDENCE-THREE: the mitochondria is the powerhouse of the cell.";
    const verdict = await runAnswerabilityPass({
        checkable,
        skipped,
        sourceText: lines.join("\n"),
        // q1 is supported (key A); q2 has NO evidence anywhere; q3's evidence says C but the key is B
        ask: windowedModel({ 1: { token: "EVIDENCE-ONE", letter: "A" }, 3: { token: "EVIDENCE-THREE", letter: "C" } }),
    });
    assert.ok(verdict);
    assert.equal(verdict.state, "review");
    const byIndex = new Map(verdict.flagged.map((f) => [f.index, f]));
    assert.equal(byIndex.get(checkable[1]!.index)?.evidence, "not_inferable");
    assert.equal(byIndex.get(checkable[2]!.index)?.evidence, "source_answer_disagrees");
    assert.equal(byIndex.get(checkable[2]!.index)?.source_choice, "C");
    assert.equal(byIndex.has(checkable[0]!.index), false);
});

test("a window the model cannot answer is not evidence: nothing is flagged on its account", async () => {
    let n = 0;
    const verdict = await runAnswerabilityPass({
        checkable,
        skipped,
        sourceText: filler(1500),
        ask: async () => {
            n += 1;
            if (n % 2 === 0) throw new Error("model fell over");
            return JSON.stringify({ answers: checkable.map((_, i) => ({ n: i + 1, derivable: false })) });
        },
    });
    // Half the windows said nothing: "no window can derive it" is not established, so no question is called underivable.
    assert.equal(verdict === null || verdict.flagged.length === 0, true);
});

test("when no window gives an answer there is no verdict (never written as a clean bill)", async () => {
    const verdict = await runAnswerabilityPass({ checkable, skipped, sourceText: filler(1500), ask: async () => "I cannot help with that." });
    assert.equal(verdict, null);
});

test("a source beyond the budget is marked partial", async () => {
    const verdict = await runAnswerabilityPass({
        checkable,
        skipped,
        sourceText: filler(6000),
        ask: async () => JSON.stringify({ answers: checkable.map((_, i) => ({ n: i + 1, derivable: true, choice: checkable[i]!.keyedLetter })) }),
    });
    assert.ok(verdict);
    assert.equal(verdict.source_partial, true);
    assert.equal(verdict.source_windows, ANSWERABILITY_MAX_WINDOWS);
    assert.ok(verdict.source_covered_chars! < verdict.source_chars);
});

test("a source that fits one call is one call", async () => {
    const calls: string[] = [];
    const verdict = await runAnswerabilityPass({
        checkable,
        skipped,
        sourceText: "EVIDENCE-ONE short source",
        ask: windowedModel({ 1: { token: "EVIDENCE-ONE", letter: "A" } }, calls),
    });
    assert.equal(calls.length, 1);
    assert.equal(verdict!.source_windows, 1);
    assert.equal(verdict!.source_partial, false);
});
