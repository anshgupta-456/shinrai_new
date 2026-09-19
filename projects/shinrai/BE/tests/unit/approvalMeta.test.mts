/**
 * approvalMeta.test.mts — advisory meta merges, never clobbers.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Two independent background checks now annotate the same grading draft — the
 * self-consistency re-grade (consistency.ts) and the evidence verification
 * (gradeEvidence.ts). They finish in an unpredictable order, and the underlying
 * `setApprovalMeta` REPLACES the column. Without a merge, whichever landed last
 * silently erased the other, and the teacher would see one signal instead of two
 * with nothing indicating anything was lost.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { mergeApprovalMeta } from "../../src/lib/approvalMeta.ts";

/** Minimal stand-in for the ns handle: getDraft + setApprovalMeta. */
function fakeHandle(initial: string | null = null) {
    const state: { meta: string | null; writes: number } = { meta: initial, writes: 0 };
    return {
        state,
        getDraft(_draftId: string) {
            return { meta: state.meta };
        },
        setApprovalMeta(_draftId: string, meta: string) {
            state.meta = meta;
            state.writes += 1;
            return 1;
        },
    };
}

test("two writers in either order both survive", () => {
    const forward = fakeHandle();
    mergeApprovalMeta(forward, "d1", { consistency: "disagree", recheck_scores: [6, 8] });
    mergeApprovalMeta(forward, "d1", { evidence: { state: "review", verified: 2 } });

    const reverse = fakeHandle();
    mergeApprovalMeta(reverse, "d1", { evidence: { state: "review", verified: 2 } });
    mergeApprovalMeta(reverse, "d1", { consistency: "disagree", recheck_scores: [6, 8] });

    for (const h of [forward, reverse]) {
        const meta = JSON.parse(h.state.meta as string);
        assert.equal(meta.consistency, "disagree");
        assert.deepEqual(meta.recheck_scores, [6, 8]);
        assert.equal(meta.evidence.state, "review");
        assert.equal(meta.evidence.verified, 2);
    }
});

test("a bare set would have lost a signal — this is what the merge prevents", () => {
    // Pin the regression directly: writing without merging drops the first verdict.
    const h = fakeHandle();
    h.setApprovalMeta("d1", JSON.stringify({ consistency: "disagree" }));
    h.setApprovalMeta("d1", JSON.stringify({ evidence: { state: "ok" } }));
    assert.equal(JSON.parse(h.state.meta as string).consistency, undefined);

    const merged = fakeHandle();
    mergeApprovalMeta(merged, "d1", { consistency: "disagree" });
    mergeApprovalMeta(merged, "d1", { evidence: { state: "ok" } });
    assert.equal(JSON.parse(merged.state.meta as string).consistency, "disagree");
});

test("the later writer wins on a key they share", () => {
    const h = fakeHandle(JSON.stringify({ evidence: { state: "review" }, keep: 1 }));
    mergeApprovalMeta(h, "d1", { evidence: { state: "ok" } });
    const meta = JSON.parse(h.state.meta as string);
    assert.equal(meta.evidence.state, "ok");
    assert.equal(meta.keep, 1, "unrelated keys are preserved");
});

test("unusable existing meta never blocks the new signal", () => {
    for (const initial of [null, "", "   ", "not json", "[1,2,3]", '"a string"', "42"]) {
        const h = fakeHandle(initial);
        const rows = mergeApprovalMeta(h, "d1", { evidence: { state: "ok" } });
        assert.equal(rows, 1);
        assert.equal(JSON.parse(h.state.meta as string).evidence.state, "ok");
    }
});

test("a throwing or missing draft still writes rather than crashing a background check", () => {
    const thrower = {
        state: { meta: null as string | null, writes: 0 },
        getDraft(): { meta: string | null } {
            throw new Error("db gone");
        },
        setApprovalMeta(_d: string, meta: string) {
            this.state.meta = meta;
            this.state.writes += 1;
            return 1;
        },
    };
    assert.equal(mergeApprovalMeta(thrower, "d1", { evidence: { state: "ok" } }), 1);
    assert.equal(JSON.parse(thrower.state.meta as string).evidence.state, "ok");

    // getDraft returning null (no such draft) must not throw either.
    const missing = {
        getDraft: () => null,
        setApprovalMeta: (_d: string, _m: string) => 0,
    };
    assert.equal(mergeApprovalMeta(missing, "nope", { evidence: { state: "ok" } }), 0);
});

test("merging is one write — no read-then-await window for a racer to slip into", () => {
    const h = fakeHandle(JSON.stringify({ consistency: "agree" }));
    mergeApprovalMeta(h, "d1", { evidence: { state: "ok" } });
    assert.equal(h.state.writes, 1);
});
