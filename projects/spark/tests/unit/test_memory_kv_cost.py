"""The one Phase 1 test with an external oracle.

Everything else in this milestone is checked against its own specification. This is
checked against 3.3 GB of KV measured on real hardware on 2026-06-07, which is why the
step exists as a step: if the arithmetic cannot reproduce a number somebody observed,
the memory design is built on a guess.
"""

from __future__ import annotations

import pytest

from spark.common.errors import ProtocolViolationError
from spark.common.units import Bytes, Tokens, gib, mib
from spark.memory.kv_cost import (
    ANCHOR_KV_BYTES_PER_TOKEN,
    ANCHOR_KV_SEQ_CONST_BYTES,
    ANCHOR_MEASURED_BYTES,
    ANCHOR_SEQUENCES,
    ANCHOR_TOKENS_PER_SEQUENCE,
    ANCHOR_TOLERANCE,
    KVTerms,
    TwoTermKVCostModel,
    anchor_residual,
    anchor_total_bytes,
)

COST = TwoTermKVCostModel()


def test_the_model_reproduces_the_measured_anchor() -> None:
    computed = anchor_total_bytes()

    assert abs(anchor_residual()) <= ANCHOR_TOLERANCE, (
        f"computed {computed} vs measured {ANCHOR_MEASURED_BYTES}"
    )
    # Stated absolutely as well, so a future change to the tolerance cannot quietly
    # widen until any number passes.
    assert 3.30e9 <= int(computed) <= 3.35e9


def test_the_anchor_is_four_sequences_of_32k_not_one_of_131k() -> None:
    # The measurement was taken at `-c 131072 -np 4`, where -c is the *total* context
    # split across four slots. Reading it per-sequence computes 11.9 GB against a
    # measured 3.3 GB, and that error looks like a broken cost model.
    assert ANCHOR_SEQUENCES * int(ANCHOR_TOKENS_PER_SEQUENCE) == 131_072

    misread = COST.sequence_bytes(KVTerms.anchor(), Tokens(131_072)) * ANCHOR_SEQUENCES

    assert int(misread) > 11e9


def test_a_single_sequence_is_linear_plus_the_constant() -> None:
    terms = KVTerms(kv_bytes_per_token=Bytes(100), kv_seq_const_bytes=Bytes(1_000))

    assert COST.sequence_bytes(terms, Tokens(10)) == 2_000


def test_the_constant_dominates_a_short_session() -> None:
    # The reason both terms are mandatory: at 4k tokens the local-window constant is
    # most of the cost, so a flat per-token model under-counts by well over half.
    terms = KVTerms.anchor()
    linear = int(ANCHOR_KV_BYTES_PER_TOKEN) * 4_096

    total = int(COST.sequence_bytes(terms, Tokens(4_096)))

    assert total - linear == int(ANCHOR_KV_SEQ_CONST_BYTES)
    assert linear / total < 0.5


def test_the_constant_is_charged_once_per_sequence() -> None:
    terms = KVTerms(kv_bytes_per_token=Bytes(10), kv_seq_const_bytes=Bytes(1_000))

    batch = COST.admit_estimate(terms, (Tokens(100), Tokens(100), Tokens(100)))

    assert batch == 3 * (1_000 + 1_000)


def test_many_small_sessions_cost_far_more_than_one_large_one() -> None:
    # 20 x 2k and 1 x 40k carry the same linear term; the difference is 19 constants,
    # which is 2.2 GB of real memory a total-tokens model cannot see.
    terms = KVTerms.anchor()

    many = COST.admit_estimate(terms, (Tokens(2_048),) * 20)
    one = COST.admit_estimate(terms, (Tokens(40_960),))

    assert int(many) - int(one) == 19 * int(ANCHOR_KV_SEQ_CONST_BYTES)
    assert int(many) - int(one) > int(gib(2))


def test_an_empty_batch_costs_nothing() -> None:
    assert COST.admit_estimate(KVTerms.anchor(), ()) == 0


def test_zero_tokens_still_costs_the_constant() -> None:
    # A sequence exists the moment it is admitted; its local windows are allocated
    # before the first token is written.
    assert COST.sequence_bytes(KVTerms.anchor(), Tokens(0)) == ANCHOR_KV_SEQ_CONST_BYTES


def test_negative_tokens_are_refused() -> None:
    with pytest.raises(ProtocolViolationError, match="must not be negative"):
        COST.sequence_bytes(KVTerms.anchor(), Tokens(-1))


@pytest.mark.parametrize("per_token", [0, -1])
def test_a_manifest_without_a_linear_term_cannot_be_priced(per_token: int) -> None:
    # No default, deliberately: a guess decides how much memory to hand a process the
    # runtime did not build, and guessing low is an out-of-memory kill.
    terms = KVTerms(kv_bytes_per_token=Bytes(per_token), kv_seq_const_bytes=Bytes(1))

    with pytest.raises(ProtocolViolationError, match="kv_bytes_per_token"):
        COST.sequence_bytes(terms, Tokens(1))


def test_a_negative_constant_term_is_refused() -> None:
    terms = KVTerms(kv_bytes_per_token=Bytes(1), kv_seq_const_bytes=Bytes(-1))

    with pytest.raises(ProtocolViolationError, match="kv_seq_const_bytes"):
        COST.sequence_bytes(terms, Tokens(1))


def test_capacity_reporting_matches_the_arithmetic() -> None:
    terms = KVTerms(kv_bytes_per_token=Bytes(1), kv_seq_const_bytes=Bytes(999))

    assert COST.max_sequences(terms, Bytes(3_000), Tokens(1)) == 3
    assert COST.max_sequences(terms, Bytes(2_999), Tokens(1)) == 2


def test_the_anchor_pool_fits_the_expected_number_of_sessions() -> None:
    # A sanity check on the production sizing: 48 GiB of KV at 32k per session.
    fits = COST.max_sequences(KVTerms.anchor(), gib(48), ANCHOR_TOKENS_PER_SEQUENCE)

    assert fits == 62


def test_the_terms_are_immutable() -> None:
    terms = KVTerms.anchor()

    with pytest.raises(AttributeError):
        terms.kv_bytes_per_token = Bytes(1)  # type: ignore[misc]


def test_the_anchor_constant_is_the_documented_116_mb() -> None:
    assert abs(int(ANCHOR_KV_SEQ_CONST_BYTES) - int(mib(110))) < int(mib(2))
