/**
 * rrf_merge.test.mts — unit tests for the C1 multi-query RRF fusion (P10·C1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * rrfMerge fuses the per-variant GBrain result lists by reciprocal-rank fusion,
 * deduping by chunk_id. A chunk ranked high across MULTIPLE variant queries should
 * outrank one that only appears in a single list — that is the recall lever.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { rrfMerge } from "../../src/lib/brainClient.ts";

// minimal BrainResult-shaped rows (only chunk_id matters for fusion)
const row = (id: string) => ({ chunk_id: id }) as never;

test("dedups by chunk_id (a chunk in two lists appears once)", () => {
    const merged = rrfMerge([[row("a"), row("b")], [row("a"), row("c")]], 10);
    const ids = merged.map((r: { chunk_id: string }) => r.chunk_id);
    assert.equal(new Set(ids).size, ids.length, "no duplicate chunk_ids");
    assert.deepEqual([...ids].sort(), ["a", "b", "c"]);
});

test("a chunk high in MULTIPLE variants outranks a single-list chunk", () => {
    // 'shared' is rank 0 in list 1 and rank 1 in list 2 → RRF sums two contributions;
    // 'solo' is only rank 0 in list 2 → one contribution. shared must come first.
    const merged = rrfMerge(
        [
            [row("shared"), row("x1"), row("x2")],
            [row("solo"), row("shared")],
        ],
        10,
    );
    assert.equal(merged[0].chunk_id, "shared", "cross-variant agreement wins");
});

test("respects topK", () => {
    const merged = rrfMerge([[row("a"), row("b"), row("c"), row("d")]], 2);
    assert.equal(merged.length, 2);
});

test("empty input → empty output (fail-soft)", () => {
    assert.deepEqual(rrfMerge([], 8), []);
    assert.deepEqual(rrfMerge([[]], 8), []);
});
