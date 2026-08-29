/**
 * examAnswerability.test.mts — D-008: derivable from the sources alone?
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The model half runs live; the CONTRACTS are pinned here: a derivable row
 * without a usable letter is not agreement, an unanswered row is not evidence
 * either way, an empty reply is "unchecked" (never written as clean), and the
 * two flag kinds map exactly to the two failure meanings.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { selectCheckable } from "../../src/lib/examConsistency.ts";
import {
    answerabilityEnabled,
    parseAnswerabilityReply,
    verdictFrom,
} from "../../src/lib/examAnswerability.ts";

const QUESTIONS = [
    { stem: "光合成を行う細胞小器官は？", choices: ["葉緑体", "ミトコンドリア", "核", "液胞"], answer: "A" },
    { stem: "水の化学式は？", choices: ["H2O", "CO2", "O2", "N2"], answer: "A" },
    { stem: "自由記述: 蒸散を説明せよ。", answer: "気孔から水蒸気が出る現象" }, // free text → skipped
];

test("parse: strict rows only — bad n, prose choices, derivable-without-letter", () => {
    const replies = parseAnswerabilityReply(
        JSON.stringify({
            answers: [
                { n: 1, derivable: true, choice: "A" },
                { n: 2, derivable: false },
                { n: 9, derivable: true, choice: "B" }, // out of range → dropped
                { n: 0, derivable: true, choice: "C" }, // out of range → dropped
                { n: 1.5, derivable: true, choice: "D" }, // non-integer → dropped
            ],
        }),
        2,
    );
    assert.equal(replies.size, 2);
    assert.deepEqual(replies.get(1), { derivable: true, choice: "A" });
    assert.deepEqual(replies.get(2), { derivable: false, choice: null });

    // derivable:true with no usable letter is incoherent → treated as NOT
    // derivable rather than invented agreement.
    const odd = parseAnswerabilityReply(
        JSON.stringify({ answers: [{ n: 1, derivable: true, choice: "the first one" }] }),
        1,
    );
    assert.deepEqual(odd.get(1), { derivable: false, choice: null });

    // No JSON at all → empty map (the caller then writes NOTHING).
    assert.equal(parseAnswerabilityReply("I cannot help with that.", 2).size, 0);
});

test("verdict: not_inferable and source_answer_disagrees mean different things", () => {
    const { checkable, ...skipped } = selectCheckable(QUESTIONS);
    assert.equal(checkable.length, 2);
    assert.equal(skipped.skipped_free_text, 1);

    const replies = new Map([
        [1, { derivable: false, choice: null }], // source can't derive q1
        [2, { derivable: true, choice: "B" as string | null }], // derives, but not the key
    ]);
    const v = verdictFrom(checkable, replies, skipped, 5000);
    assert.equal(v.state, "review");
    assert.equal(v.checked, 2);
    assert.equal(v.verified, 0);
    assert.deepEqual(
        v.flagged.map((f) => [f.index, f.evidence, f.source_choice ?? null]),
        [
            [1, "not_inferable", null],
            [2, "source_answer_disagrees", "B"],
        ],
    );
    assert.equal(v.source_chars, 5000);
});

test("verdict: agreement verifies; an unanswered row is not evidence either way", () => {
    const { checkable, ...skipped } = selectCheckable(QUESTIONS);
    const replies = new Map([[1, { derivable: true, choice: "A" as string | null }]]);
    const v = verdictFrom(checkable, replies, skipped, 100);
    assert.equal(v.state, "ok"); // q2 unanswered → no flag fabricated
    assert.equal(v.verified, 1);
    assert.equal(v.checked, 1);
    assert.deepEqual(v.flagged, []);
});

test("kill-switch: default on, '0' disables", () => {
    assert.equal(answerabilityEnabled({} as NodeJS.ProcessEnv), true);
    assert.equal(answerabilityEnabled({ SHINRAI_EXAM_ANSWERABILITY: "0" } as NodeJS.ProcessEnv), false);
    assert.equal(answerabilityEnabled({ SHINRAI_EXAM_ANSWERABILITY: "1" } as NodeJS.ProcessEnv), true);
});
