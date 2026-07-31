"""S3-M3 — prefill is quadratic, and the fairness bucket must charge it that way."""

from __future__ import annotations

import pytest

from spark.scheduler.request import prefill_cost


def test_a_short_prompt_is_still_priced_close_to_its_token_count() -> None:
    """Ordinary traffic must not be silently re-throttled by this change.

    Below the scale the quadratic term is small, so a deployment's existing bucket capacity
    keeps meaning roughly what it meant before.
    """
    assert int(prefill_cost(100)) == 100 + 10


def test_a_long_prompt_costs_more_than_the_same_tokens_split_up() -> None:
    """**C2, stated as the property it protects.**

    One 200k prompt against a hundred 2k prompts: the same tokens, wildly different prefill
    work. A token-linear bucket priced them identically, which let the single request the
    bucket exists to restrain through as though it were ordinary traffic.
    """
    one_long = int(prefill_cost(200_000))
    many_short = 100 * int(prefill_cost(2_000))

    assert one_long > many_short
    assert one_long > 10 * many_short, "the gap should be large at Gemma 4's window, not marginal"


@pytest.mark.parametrize("tokens", [0, 1, 512, 4_096, 32_768, 262_144])
def test_cost_is_monotonic_in_prompt_length(tokens: int) -> None:
    """A longer prompt must never cost less. Without this, a caller could pad to pay less."""
    assert int(prefill_cost(tokens)) >= int(prefill_cost(max(0, tokens - 1)))


def test_cost_is_superlinear() -> None:
    """Doubling the prompt must more than double the cost — the definition of the fix."""
    assert int(prefill_cost(20_000)) > 2 * int(prefill_cost(10_000))


def test_an_empty_prompt_costs_nothing() -> None:
    assert int(prefill_cost(0)) == 0


def test_a_negative_estimate_clamps_rather_than_raising() -> None:
    """A malformed estimate is the gateway's to reject. A cost function that raised would turn
    a bad request into a scheduler fault."""
    assert int(prefill_cost(-1)) == 0
