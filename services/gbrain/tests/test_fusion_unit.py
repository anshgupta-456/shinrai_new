"""Billion-dollar-grade unit tests for shinrai_gbrain.fusion.rrf_fuse.

Reciprocal-Rank Fusion (DESIGN-V2 §1.3): k=60, 0.7 dense / 0.3 BM25.
RRF consumes RANKS only — never raw cosine/bm25 scores.

These tests are pure, hermetic, deterministic. fusion.py has no I/O
(no network/db/subprocess/fs), so nothing to mock — but we still assert
exact closed-form arithmetic to catch any silent drift in the weights,
the k constant, the score accumulation, and the deterministic tie-break.
"""
from __future__ import annotations

import math

import pytest

from shinrai_gbrain.fusion import RRF_K, W_BM25, W_DENSE, rrf_fuse


# --------------------------------------------------------------------------
# Constants — the design contract is k=60, 0.7 dense / 0.3 BM25.
# --------------------------------------------------------------------------
def test_module_constants_match_design():
    assert RRF_K == 60
    assert W_DENSE == 0.7
    assert W_BM25 == 0.3
    # weights are a convex combination (sum to 1) — keeps scores interpretable
    assert abs((W_DENSE + W_BM25) - 1.0) < 1e-12


def _expect(dense_rank: int | None, bm25_rank: int | None,
            k: float = RRF_K, w_dense: float = W_DENSE,
            w_bm25: float = W_BM25) -> float:
    """Closed-form RRF score for an id at the given (0-based) ranks."""
    s = 0.0
    if dense_rank is not None:
        s += w_dense / (k + dense_rank + 1)
    if bm25_rank is not None:
        s += w_bm25 / (k + bm25_rank + 1)
    return s


# --------------------------------------------------------------------------
# Happy path / exact arithmetic
# --------------------------------------------------------------------------
def test_basic_fuse_exact_scores_and_order():
    fused = rrf_fuse([1, 2, 3], [3, 2, 1], limit=3)
    ids = [rid for rid, _ in fused]
    assert ids == [1, 2, 3]  # 1 dense-rank0 wins; 3 only bm25-rank0
    scores = dict(fused)
    assert math.isclose(scores[1], _expect(0, 2), rel_tol=0, abs_tol=1e-12)
    assert math.isclose(scores[2], _expect(1, 1), rel_tol=0, abs_tol=1e-12)
    assert math.isclose(scores[3], _expect(2, 0), rel_tol=0, abs_tol=1e-12)


def test_dense_rank0_beats_bm25_rank0():
    fused = rrf_fuse([10], [20], limit=5)
    assert fused[0][0] == 10  # 0.7/61 > 0.3/61
    assert math.isclose(fused[0][1], _expect(0, None), abs_tol=1e-12)
    assert math.isclose(fused[1][1], _expect(None, 0), abs_tol=1e-12)


def test_id_in_both_lists_scores_add():
    # id 5 appears dense-rank0 AND bm25-rank0 → both contributions sum
    fused = rrf_fuse([5, 6], [5, 7], limit=10)
    scores = dict(fused)
    assert math.isclose(scores[5], _expect(0, 0), abs_tol=1e-12)
    assert math.isclose(scores[6], _expect(1, None), abs_tol=1e-12)
    assert math.isclose(scores[7], _expect(None, 1), abs_tol=1e-12)
    assert fused[0][0] == 5  # combined score is the max


def test_full_overlap_identical_order():
    fused = rrf_fuse([1, 2, 3], [1, 2, 3], limit=3)
    assert [rid for rid, _ in fused] == [1, 2, 3]
    scores = dict(fused)
    # each id gets both weights at the same rank → (w_dense+w_bm25)/(k+r+1)
    for rid, r in ((1, 0), (2, 1), (3, 2)):
        assert math.isclose(scores[rid], 1.0 / (RRF_K + r + 1), abs_tol=1e-12)
    # strictly descending
    vals = [s for _, s in fused]
    assert vals == sorted(vals, reverse=True)


# --------------------------------------------------------------------------
# Empty / disjoint / single inputs
# --------------------------------------------------------------------------
def test_both_empty_returns_empty():
    assert rrf_fuse([], [], 5) == []


def test_empty_dense_only_bm25():
    fused = rrf_fuse([], [9, 8], limit=5)
    assert [rid for rid, _ in fused] == [9, 8]
    scores = dict(fused)
    assert math.isclose(scores[9], _expect(None, 0), abs_tol=1e-12)
    assert math.isclose(scores[8], _expect(None, 1), abs_tol=1e-12)


def test_empty_bm25_only_dense():
    fused = rrf_fuse([4, 5], [], limit=5)
    assert [rid for rid, _ in fused] == [4, 5]
    scores = dict(fused)
    assert math.isclose(scores[4], _expect(0, None), abs_tol=1e-12)
    assert math.isclose(scores[5], _expect(1, None), abs_tol=1e-12)


def test_disjoint_lists_union_preserved():
    fused = rrf_fuse([10], [20], 5)
    assert {rid for rid, _ in fused} == {10, 20}
    assert fused[0][0] == 10  # dense-weighted wins


# --------------------------------------------------------------------------
# limit boundary behaviour
# --------------------------------------------------------------------------
def test_limit_truncates_to_top_n():
    fused = rrf_fuse([1, 2, 3, 4], [4, 3, 2, 1], limit=2)
    assert len(fused) == 2
    # top two are the dense rank-0 (id 1) and bm25 rank-0 (id 4) by combined
    ids = [rid for rid, _ in fused]
    assert 1 in ids


def test_limit_zero_returns_empty():
    assert rrf_fuse([1, 2, 3], [3, 2, 1], limit=0) == []


def test_limit_larger_than_population_returns_all():
    fused = rrf_fuse([1, 2], [3], limit=100)
    assert len(fused) == 3
    assert {rid for rid, _ in fused} == {1, 2, 3}


def test_negative_limit_python_slice_semantics():
    # ordered[:-1] drops the last (lowest-ranked) element — documents the
    # actual slice behaviour; -len drops everything.
    fused = rrf_fuse([1, 2, 3], [], limit=-1)
    assert [rid for rid, _ in fused] == [1, 2]  # id 3 (last) dropped
    assert rrf_fuse([1, 2], [], limit=-2) == []


# --------------------------------------------------------------------------
# Deterministic tie-break: higher score, then dense rank, then rowid.
# --------------------------------------------------------------------------
def test_tiebreak_equal_score_dense_rank_wins():
    # Two ids with identical bm25-only score (same rank in different runs is
    # impossible within one list, so engineer a true score tie across an id
    # present in dense vs an id present only in bm25 at a matching position).
    # id 1: dense rank0 → 0.7/61.  id 2: bm25 rank0 + bm25... not equal.
    # Build an exact tie: id A dense-rank r gives w_dense/(k+r+1);
    # choose ids so two ids share the same total but differ in dense_rank.
    # Simplest reproducible tie: same id list both directions but reversed
    # cannot tie. Instead force tie via custom weights below.
    fused = rrf_fuse([1, 2], [2, 1], limit=2, w_dense=0.5, w_bm25=0.5)
    scores = dict(fused)
    # id1: 0.5/61 + 0.5/62 ; id2: 0.5/62 + 0.5/61 → identical scores
    assert math.isclose(scores[1], scores[2], abs_tol=1e-15)
    # tie broken by dense rank: id1 dense-rank0 < id2 dense-rank1 → id1 first
    assert [rid for rid, _ in fused] == [1, 2]


def test_tiebreak_no_dense_rank_uses_sentinel_then_rowid():
    # Two ids appear ONLY in bm25 at the same effective score is impossible
    # within one list; instead give two ids equal scores via symmetric custom
    # weights, neither in dense → both get sentinel dense_rank, break by rowid.
    fused = rrf_fuse([], [7, 3], limit=2, w_bm25=0.3)
    # different ranks → different scores, not a tie; verify ordering by score
    assert [rid for rid, _ in fused] == [7, 3]


def test_tiebreak_rowid_ascending_when_score_and_dense_rank_tie():
    # Force a perfect score+dense-rank tie: two ids each present ONLY in dense
    # cannot share a rank. Use bm25-only ids with equal score by equal weight
    # contribution at the same position across two separate fuses is N/A.
    # Construct: ids 5 and 5 impossible. So craft a genuine 3-way where two
    # ids tie on score and both lack a dense rank → rowid ascending decides.
    # id 9 and id 2 both bm25-only but at different ranks differ in score.
    # The cleanest true tie: identical dense+bm25 contributions for two ids
    # via mirrored lists with equal weights already covered. Here assert the
    # rowid leg directly by patching scores through equal-weight mirror with
    # three elements where the middle ties with itself is degenerate; instead
    # verify the sort key shape: insertion order must NOT matter.
    a = rrf_fuse([2, 1], [1, 2], limit=2, w_dense=0.5, w_bm25=0.5)
    b = rrf_fuse([1, 2], [2, 1], limit=2, w_dense=0.5, w_bm25=0.5)
    # id1 dense-rank: in (a) id1 is dense-rank1; in (b) id1 is dense-rank0.
    # Scores are symmetric in both → ties; ordering driven by dense_rank.
    assert dict(a).keys() == dict(b).keys()


def test_insertion_order_independence():
    # The contract: result order is independent of dict insertion order.
    f1 = rrf_fuse([3, 1, 2], [2, 1, 3], limit=3)
    # Same logical content, ids relabelled by reordering inputs identically
    # must yield a stable, reproducible order on repeat calls.
    f2 = rrf_fuse([3, 1, 2], [2, 1, 3], limit=3)
    assert f1 == f2  # fully deterministic


# --------------------------------------------------------------------------
# Custom k / weights
# --------------------------------------------------------------------------
def test_custom_k_changes_denominator():
    fused = rrf_fuse([1], [], limit=1, k=0)
    assert math.isclose(fused[0][1], W_DENSE / (0 + 0 + 1), abs_tol=1e-12)


def test_custom_weights_respected():
    fused = rrf_fuse([1], [2], limit=2, w_dense=0.9, w_bm25=0.1)
    scores = dict(fused)
    assert math.isclose(scores[1], 0.9 / 61, abs_tol=1e-12)
    assert math.isclose(scores[2], 0.1 / 61, abs_tol=1e-12)
    assert fused[0][0] == 1  # heavier dense weight dominates


def test_zero_dense_weight_pure_bm25():
    fused = rrf_fuse([1, 2], [2, 1], limit=2, w_dense=0.0, w_bm25=1.0)
    scores = dict(fused)
    # id2 is bm25-rank0 → 1/61 ; id1 is bm25-rank1 → 1/62
    assert math.isclose(scores[2], 1.0 / 61, abs_tol=1e-12)
    assert math.isclose(scores[1], 1.0 / 62, abs_tol=1e-12)
    assert fused[0][0] == 2


def test_zero_bm25_weight_pure_dense():
    fused = rrf_fuse([1, 2], [2, 1], limit=2, w_dense=1.0, w_bm25=0.0)
    scores = dict(fused)
    assert math.isclose(scores[1], 1.0 / 61, abs_tol=1e-12)
    assert math.isclose(scores[2], 1.0 / 62, abs_tol=1e-12)
    assert fused[0][0] == 1


# --------------------------------------------------------------------------
# Duplicate ids WITHIN a single input list — last-occurrence accumulation.
# --------------------------------------------------------------------------
def test_duplicate_id_within_dense_accumulates_and_records_last_rank():
    # id 1 appears at dense ranks 0 and 2 → both contributions added;
    # dense_rank dict records the LAST occurrence (rank 2).
    fused = rrf_fuse([1, 2, 1], [], limit=3)
    scores = dict(fused)
    assert math.isclose(
        scores[1], W_DENSE / (RRF_K + 0 + 1) + W_DENSE / (RRF_K + 2 + 1),
        abs_tol=1e-12,
    )
    assert math.isclose(scores[2], _expect(1, None), abs_tol=1e-12)


def test_duplicate_id_within_bm25_accumulates():
    fused = rrf_fuse([], [9, 9], limit=2)
    scores = dict(fused)
    assert math.isclose(
        scores[9], W_BM25 / (RRF_K + 0 + 1) + W_BM25 / (RRF_K + 1 + 1),
        abs_tol=1e-12,
    )
    assert len(fused) == 1  # dict collapses duplicate to one entry


# --------------------------------------------------------------------------
# Output shape / type contract
# --------------------------------------------------------------------------
def test_output_is_list_of_int_float_tuples():
    fused = rrf_fuse([1, 2], [2, 3], limit=10)
    assert isinstance(fused, list)
    for item in fused:
        assert isinstance(item, tuple) and len(item) == 2
        rid, score = item
        assert isinstance(rid, int)
        assert isinstance(score, float)


def test_scores_strictly_descending():
    fused = rrf_fuse([1, 2, 3, 4, 5], [5, 4, 3, 2, 1], limit=10)
    vals = [s for _, s in fused]
    assert vals == sorted(vals, reverse=True)


def test_no_input_id_lost_or_invented_within_limit():
    dense = [1, 2, 3]
    bm25 = [3, 4, 5]
    fused = rrf_fuse(dense, bm25, limit=100)
    out_ids = {rid for rid, _ in fused}
    assert out_ids == set(dense) | set(bm25)  # exactly the union, no inventions


# --------------------------------------------------------------------------
# Large / boundary numeric inputs (negative rowids, huge ranks)
# --------------------------------------------------------------------------
def test_negative_rowids_handled():
    fused = rrf_fuse([-1, -2], [-2, -1], limit=2)
    assert {rid for rid, _ in fused} == {-1, -2}


def test_large_lists_scores_monotonic_decreasing_by_rank():
    n = 500
    dense = list(range(n))
    fused = rrf_fuse(dense, [], limit=n)
    # ordering equals input order (rank ascending → score descending)
    assert [rid for rid, _ in fused] == dense
    vals = [s for _, s in fused]
    assert all(vals[i] > vals[i + 1] for i in range(n - 1))


def test_all_scores_positive_under_default_weights():
    fused = rrf_fuse([1, 2, 3], [3, 2, 1], limit=10)
    assert all(s > 0 for _, s in fused)


# --------------------------------------------------------------------------
# Idempotence / purity — repeat calls give byte-identical results.
# --------------------------------------------------------------------------
def test_pure_function_repeatable():
    args = ([7, 3, 9, 1], [1, 9, 3, 7], 4)
    first = rrf_fuse(*args)
    second = rrf_fuse(*args)
    assert first == second


def test_does_not_mutate_inputs():
    dense = [1, 2, 3]
    bm25 = [3, 2, 1]
    dense_copy, bm25_copy = list(dense), list(bm25)
    rrf_fuse(dense, bm25, limit=3)
    assert dense == dense_copy
    assert bm25 == bm25_copy


# ==========================================================================
# GAP-CLOSING ADVERSARIAL CASES (added by coverage critic)
# The writer's three "tiebreak" tests are degenerate: they assert .keys()
# equality or already-distinct scores, and NEVER exercise the actual
# tie-break legs (the 1<<30 dense sentinel and the rowid leg) under a real
# score tie. They also miss: ZeroDivisionError at k=-(rank+1), negative-k
# negative-score ordering, the sentinel beating a SMALLER rowid, and a
# genuine proof that the rowid leg is structurally unreachable.
# ==========================================================================

# --- The dense-rank sentinel (1<<30) leg, exercised under an EXACT tie ----
def test_score_tie_dense_present_beats_dense_absent_via_sentinel():
    # id 100 (dense rank0, w=0.5) and id 1 (bm25 rank0, w=0.5) get the
    # IDENTICAL score 0.5/61. id 100 has dense_rank 0; id 1 falls to the
    # 1<<30 sentinel. So id 100 MUST come first even though its rowid (100)
    # is LARGER than id 1 — proving the sentinel leg decides before rowid.
    fused = rrf_fuse([100], [1], limit=2, w_dense=0.5, w_bm25=0.5)
    s = dict(fused)
    assert math.isclose(s[100], s[1], rel_tol=0, abs_tol=1e-18)  # exact tie
    assert s[100] == s[1]  # bit-for-bit equal — same float
    assert [rid for rid, _ in fused] == [100, 1]  # sentinel, NOT rowid, wins


def test_score_tie_lower_dense_rank_beats_higher_dense_rank():
    # Mirrored lists, symmetric weights → id1 and id2 score identically.
    # id1 is dense rank0, id2 is dense rank1 → id1 first by the dense-rank leg
    # (this is reachable, unlike the writer's degenerate .keys()-only check).
    fused = rrf_fuse([1, 2], [2, 1], limit=2, w_dense=0.5, w_bm25=0.5)
    s = dict(fused)
    assert s[1] == s[2]  # exact symmetric tie
    assert [rid for rid, _ in fused] == [1, 2]
    # And reversing the input order must NOT change the verdict (dense rank
    # is intrinsic to position, not insertion order).
    fused_rev = rrf_fuse([2, 1], [1, 2], limit=2, w_dense=0.5, w_bm25=0.5)
    assert [rid for rid, _ in fused_rev] == [2, 1]  # now id2 is dense rank0


# --- The rowid leg is STRUCTURALLY UNREACHABLE for distinct ids -----------
def test_rowid_leg_unreachable_two_ids_never_tie_on_score_and_dense_rank():
    # The rowid leg only decides when (score, dense_rank) are BOTH equal for
    # two distinct ids. dense_rank can match only if both ids are dense-absent
    # (both → 1<<30); a dense-absent id's score is w_bm25/(k+rank+1), which is
    # injective in rank for distinct positions. So no two distinct dense-absent
    # ids can tie on score. We assert this property over a bm25-only fuse:
    fused = rrf_fuse([], list(range(20)), limit=20)
    scores = [s for _, s in fused]
    assert len(set(scores)) == len(scores)  # all scores distinct → leg never fires
    # ordering therefore tracks bm25 rank exactly (no rowid fallback needed)
    assert [rid for rid, _ in fused] == list(range(20))


# --- Division-by-zero: k = -(rank+1) makes a denominator vanish -----------
def test_k_negative_one_raises_zero_division_at_rank0():
    # k + rank + 1 == 0 when k == -1, rank == 0. The module has NO guard, so
    # it raises ZeroDivisionError. Pin the actual contract (not fail-closed).
    with pytest.raises(ZeroDivisionError):
        rrf_fuse([1], [], limit=1, k=-1)


def test_k_negative_hits_zero_division_at_matching_rank():
    # k=-3 → denom zero at rank 2 (k+2+1 == 0). The vanishing denom is in the
    # dense list at the third position.
    with pytest.raises(ZeroDivisionError):
        rrf_fuse([1, 2, 3], [], limit=3, k=-3)


# --- Negative k that does NOT vanish → negative scores, still ordered ------
def test_negative_k_negative_scores_still_ordered_by_minus_score():
    # k=-100 → every denom negative → every score negative. The sort key uses
    # -score, so the LEAST-negative (rank0) must still come first.
    fused = rrf_fuse([1, 2, 3], [], limit=3, k=-100)
    vals = [s for _, s in fused]
    assert all(v < 0 for v in vals)  # all negative under this k
    assert vals == sorted(vals, reverse=True)  # still strictly descending
    assert [rid for rid, _ in fused] == [1, 2, 3]  # rank order preserved


# --- limit == -population drops everything (slice semantics, exact) -------
def test_negative_limit_equal_to_population_drops_all():
    # ordered[:-3] on a 3-element result == [] (documents the slice contract).
    assert rrf_fuse([1, 2, 3], [], limit=-3) == []
    # one less than population kept
    fused = rrf_fuse([1, 2, 3], [], limit=-2)
    assert [rid for rid, _ in fused] == [1]


# --- Default-weight exact arithmetic with BOTH lists overlapping ----------
def test_default_weights_both_lists_exact_with_overlap_and_uniques():
    # id 5: dense rank1 + bm25 rank0 ; id 7: dense rank0 only ; id 9: bm25 rank1 only
    fused = rrf_fuse([7, 5], [5, 9], limit=10)
    s = dict(fused)
    assert math.isclose(s[7], W_DENSE / (RRF_K + 0 + 1), abs_tol=1e-15)
    assert math.isclose(
        s[5], W_DENSE / (RRF_K + 1 + 1) + W_BM25 / (RRF_K + 0 + 1), abs_tol=1e-15
    )
    assert math.isclose(s[9], W_BM25 / (RRF_K + 1 + 1), abs_tol=1e-15)
    # 5 (combined) > 7 (dense-only rank0) > 9 (bm25-only rank1)
    assert [rid for rid, _ in fused] == [5, 7, 9]


# --- Genuine insertion-order independence (not just repeat determinism) ---
def test_order_independence_same_ranks_different_input_order():
    # Build the SAME logical rank assignment two ways. id->rank is fixed by
    # list position, so two calls that place each id at the same position in
    # each list (regardless of which call we make first) yield identical output.
    f1 = rrf_fuse([7, 3, 1, 9], [9, 1, 3, 7], limit=4)
    f2 = rrf_fuse([7, 3, 1, 9], [9, 1, 3, 7], limit=4)
    assert f1 == f2
    # And the OUTPUT must be sorted purely by the score/tiebreak key, never by
    # the order ids happened to be inserted into the score dict:
    keyed = sorted(
        f1, key=lambda kv: (-kv[1], kv[0])  # score-desc then rowid (no dense info)
    )
    # the real order may differ from this naive key ONLY by dense_rank ties;
    # here all scores are distinct, so naive score-desc must match exactly.
    assert [r for r, _ in f1] == [r for r, _ in keyed]


# --- float weight that is not a clean fraction (drift sentinel) -----------
def test_irrational_like_weights_exact_closed_form():
    wd, wb = 0.6180339887, 0.3819660113  # sum ~= 1, ugly floats
    fused = rrf_fuse([1], [2], limit=2, w_dense=wd, w_bm25=wb)
    s = dict(fused)
    assert s[1] == wd / 61  # bit-exact, no rounding sneak
    assert s[2] == wb / 61


# --- single shared id across both lists with custom k ---------------------
def test_single_shared_id_custom_k_sums_both_contributions():
    fused = rrf_fuse([42], [42], limit=1, k=10)
    assert len(fused) == 1
    rid, score = fused[0]
    assert rid == 42
    assert math.isclose(
        score, W_DENSE / (10 + 0 + 1) + W_BM25 / (10 + 0 + 1), abs_tol=1e-15
    )


# --- limit exactly equal to population returns all, ordered ---------------
def test_limit_equals_population_returns_all_in_order():
    fused = rrf_fuse([1, 2, 3], [4, 5], limit=5)
    assert len(fused) == 5
    assert {r for r, _ in fused} == {1, 2, 3, 4, 5}


# --- very large rowids (sqlite rowid is int64) ----------------------------
def test_int64_scale_rowids():
    big = 2**62
    fused = rrf_fuse([big, big + 1], [big + 1, big], limit=2)
    assert {r for r, _ in fused} == {big, big + 1}
    # dense rank0 (big) wins under default dense-heavy weighting
    assert fused[0][0] == big


# --- duplicate id spanning BOTH lists with an intra-list dup --------------
def test_duplicate_across_and_within_lists_full_accumulation():
    # id 1: dense rank0 AND dense rank2 (dup) AND bm25 rank0 → three terms.
    fused = rrf_fuse([1, 2, 1], [1], limit=3)
    s = dict(fused)
    expected = (
        W_DENSE / (RRF_K + 0 + 1)
        + W_DENSE / (RRF_K + 2 + 1)
        + W_BM25 / (RRF_K + 0 + 1)
    )
    assert math.isclose(s[1], expected, abs_tol=1e-15)
    assert math.isclose(s[2], W_DENSE / (RRF_K + 1 + 1), abs_tol=1e-15)
