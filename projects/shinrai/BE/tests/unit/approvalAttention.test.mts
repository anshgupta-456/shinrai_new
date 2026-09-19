/**
 * approvalAttention.test.mts — batch review ordering (E2.2/E2.5).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A class of 30 arrives as 30 drafts. If the four that are wrong sit anywhere
 * but the top, the reviewer skims — which is the failure the human gate exists
 * to prevent. These pin the ordering and, more importantly, that "clean" is
 * only ever claimed when nothing came back negative.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    attentionOf,
    byAttention,
    partitionBatch,
    scoreFromDraftBody,
} from "../../../frontend/src/lib/approvalAttention.ts";

const meta = (o: unknown) => JSON.stringify(o);

test("a draft with no advisory verdicts is clean and sorts last", () => {
    const v = attentionOf(undefined);
    assert.equal(v.clean, true);
    assert.equal(v.rank, 99);
    assert.deepEqual(v.reasons, []);
});

test("a duplicate grade outranks every other reason", () => {
    const dup = attentionOf(meta({ evidence: { duplicate_of: ["draft_x"], state: "ok" } }));
    assert.equal(dup.rank, 0);
    assert.ok(dup.reasons.includes("duplicate"));
    assert.equal(dup.clean, false);

    // Ranked above an unreadable submission, which is otherwise the worst.
    const unreadable = attentionOf(meta({ evidence: { state: "unreadable" } }));
    assert.ok(dup.rank < unreadable.rank);
});

test("severity order: duplicate < unreadable < evidence < consistency", () => {
    const ranks = [
        attentionOf(meta({ evidence: { duplicate_of: ["d"] } })).rank,
        attentionOf(meta({ evidence: { state: "unreadable" } })).rank,
        attentionOf(meta({ evidence: { flagged: [{ question_id: "q1" }] } })).rank,
        attentionOf(meta({ consistency: "disagree" })).rank,
    ];
    assert.deepEqual([...ranks].sort((a, b) => a - b), ranks, "ranks must already ascend");
});

test("arithmetic problems are flagged, not silently accepted", () => {
    assert.ok(attentionOf(meta({ evidence: { bounds_ok: false } })).reasons.includes("bounds"));
    assert.ok(
        attentionOf(meta({ evidence: { score_matches_items: false } })).reasons.includes(
            "score_mismatch",
        ),
    );
    // A TRUE score match must not be read as a problem.
    assert.equal(attentionOf(meta({ evidence: { score_matches_items: true } })).clean, true);
});

test("an empty flagged list is not a problem", () => {
    // The BE writes `flagged: []` when everything verified. Treating an empty
    // array as a finding would mark every clean sheet as needing review.
    assert.equal(attentionOf(meta({ evidence: { state: "ok", flagged: [] } })).clean, true);
});

test("unparseable or hostile meta never crashes, and never claims clean falsely", () => {
    for (const bad of ["not json", "[1,2,3]", '"a string"', "", undefined]) {
        const v = attentionOf(bad);
        // No verdicts readable → nothing came back negative → clean. The point
        // is that it must not throw and must not invent a reason.
        assert.equal(v.clean, true);
        assert.deepEqual(v.reasons, []);
    }
});

test("byAttention puts the ones needing a human first, stably", () => {
    const rows = [
        { id: "clean-1", meta: undefined },
        { id: "flagged", meta: meta({ evidence: { flagged: [{ question_id: "q1" }] } }) },
        { id: "clean-2", meta: meta({ evidence: { state: "ok", flagged: [] } }) },
        { id: "dupe", meta: meta({ evidence: { duplicate_of: ["x"] } }) },
        { id: "clean-3", meta: undefined },
    ];
    const ordered = byAttention(rows).map((r) => r.id);
    assert.deepEqual(ordered, ["dupe", "flagged", "clean-1", "clean-2", "clean-3"]);
    // Within a rank the original order survives — a reviewer's place in a long
    // list must not shuffle between polls.
    assert.deepEqual(ordered.slice(2), ["clean-1", "clean-2", "clean-3"]);
});

test("clean means 'nothing we checked came back wrong', never 'correct'", () => {
    // A sheet whose evidence verified is clean HERE even though the grade could
    // still be wrong — the machine cannot know that, and the copy must not imply it.
    const v = attentionOf(meta({ evidence: { state: "ok", verified: 5, items: 5, flagged: [] } }));
    assert.equal(v.clean, true);
    assert.deepEqual(v.reasons, []);
});

test("partitionBatch splits flagged from clean and keeps attention order", () => {
    const rows = [
        { id: "clean-a", meta: undefined },
        { id: "flagged", meta: meta({ evidence: { flagged: [{ question_id: "q1" }] } }) },
        { id: "clean-b", meta: meta({ evidence: { state: "ok", flagged: [] } }) },
        { id: "dupe", meta: meta({ evidence: { duplicate_of: ["x"] } }) },
    ];
    const { flagged, clean } = partitionBatch(rows);
    assert.deepEqual(
        flagged.map((r) => r.id),
        ["dupe", "flagged"],
    );
    assert.deepEqual(
        clean.map((r) => r.id),
        ["clean-a", "clean-b"],
    );
});

test("scoreFromDraftBody reads the sealed score and ignores empty", () => {
    assert.equal(scoreFromDraftBody({ score: "12/20" }), "12/20");
    assert.equal(scoreFromDraftBody({ score: "  " }), null);
    assert.equal(scoreFromDraftBody({}), null);
    assert.equal(scoreFromDraftBody(undefined), null);
});
