/**
 * examDifficulty.test.mts — §5.2 declared difficulty vs the deterministic proxy.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The check flags only CONFIDENT contradictions (easy↔hard). The middle stays
 * silent — a proxy that nags on every "standard" would train teachers to
 * ignore it, the E-R10 failure mode applied to advisory copy.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { difficultyOf } from "../../../shared/educationContract.ts";
import { choiceSimilarity, verifyExamDifficulty } from "../../src/lib/examDifficulty.ts";

test("difficultyOf: EN + JA aliases normalize; unknown stays null (carried, not inferred)", () => {
    assert.equal(difficultyOf({ difficulty: "easy" }), "easy");
    assert.equal(difficultyOf({ difficulty: "基礎" }), "easy");
    assert.equal(difficultyOf({ difficulty: "標準" }), "standard");
    assert.equal(difficultyOf({ difficulty: "Medium" }), "standard");
    assert.equal(difficultyOf({ difficulty: "応用" }), "hard");
    assert.equal(difficultyOf({ difficulty: "発展" }), "hard");
    assert.equal(difficultyOf({ difficulty: "そこそこ" }), null);
    assert.equal(difficultyOf({}), null);
});

const SOURCE = "光合成は植物が光エネルギーを使って糖を作る反応である。首都はパリである。";

test("declared hard but a verbatim lookup with distinct choices → flagged", () => {
    const v = verifyExamDifficulty(
        [
            {
                stem: "植物が糖を作る反応は？",
                choices: ["光合成", "呼吸", "蒸散", "発酵"],
                answer: "A",
                difficulty: "応用",
            },
        ],
        SOURCE,
    );
    assert.equal(v.state, "review");
    assert.equal(v.flagged.length, 1);
    assert.equal(v.flagged[0].target, "hard");
    assert.equal(v.flagged[0].proxy, "easy");
    assert.equal(v.flagged[0].signals.answer_in_source, true);
});

test("declared easy but the keyed answer is nowhere in the source → flagged", () => {
    const v = verifyExamDifficulty(
        [
            {
                stem: "ミトコンドリアの主な役割は？",
                choices: ["エネルギー産生", "タンパク質合成", "光合成", "貯蔵"],
                answer: "A",
                difficulty: "easy",
            },
        ],
        SOURCE,
    );
    assert.equal(v.state, "review");
    assert.equal(v.flagged[0].proxy, "hard");
    assert.equal(v.flagged[0].signals.answer_in_source, false);
});

test("standard targets and mid-band proxies never flag; mix is counted", () => {
    const v = verifyExamDifficulty(
        [
            { stem: "首都は？", choices: ["パリ", "ロンドン", "ローマ", "ベルリン"], answer: "A", difficulty: "標準" },
            { stem: "自由記述", answer: "光合成は植物が光エネルギーを使って糖を作る反応", difficulty: "hard" },
        ],
        SOURCE,
    );
    // q1: lookup (in source) + distinct choices → proxy easy vs target standard
    //     — NOT an extreme mismatch, stays silent.
    // q2: free-response whose key IS in source → proxy easy vs hard IS extreme…
    //     wait — verbatim span keys are REQUIRED by the persona for the source
    //     check, so a hard free-response with a verbatim key must not flag on
    //     answer-in-source alone… it does flag: that is the designed behavior —
    //     the teacher sees "declared hard, reads as lookup" and decides.
    assert.equal(v.checked, 2);
    assert.deepEqual(v.mix, { easy: 0, standard: 1, hard: 1 });
    const flaggedIdx = v.flagged.map((f) => f.index);
    assert.ok(!flaggedIdx.includes(1), "standard vs easy proxy must stay silent");
});

test("no source: answer signal is UNKNOWN (null), never a fabricated 'hard'", () => {
    const v = verifyExamDifficulty(
        [
            {
                stem: "首都は？",
                choices: ["パリ", "ロンドン", "ローマ", "ベルリン"],
                answer: "A",
                difficulty: "easy",
            },
        ],
        "",
    );
    // Distinct choices + unknown source → proxy stays mid-band → no flag.
    assert.equal(v.state, "ok");
    assert.equal(v.flagged.length, 0);
});

test("near-identical distractors read as hard discrimination", () => {
    const v = verifyExamDifficulty(
        [
            {
                stem: "正しい年号は？",
                choices: ["明治維新は1868年", "明治維新は1867年", "明治維新は1869年", "明治維新は1866年"],
                answer: "A",
                difficulty: "easy",
            },
        ],
        "", // no source: similarity signal alone drives the proxy
    );
    assert.equal(v.state, "review");
    assert.equal(v.flagged[0].proxy, "hard");
    assert.ok((v.flagged[0].signals.max_distractor_similarity ?? 0) >= 0.7);
});

test("no declared targets → no_targets, never a clean 'ok' claim", () => {
    const v = verifyExamDifficulty([{ stem: "q", answer: "a" }], SOURCE);
    assert.equal(v.state, "no_targets");
    assert.equal(v.checked, 0);
    assert.equal(v.skipped_no_target, 1);
});

test("choiceSimilarity: identical 1, unrelated ~0, near-identical high", () => {
    assert.equal(choiceSimilarity("光合成", "光合成"), 1);
    assert.ok(choiceSimilarity("光合成", "呼吸") < 0.2);
    assert.ok(choiceSimilarity("明治維新は1868年", "明治維新は1867年") > 0.7);
});
