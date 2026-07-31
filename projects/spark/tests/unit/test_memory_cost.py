"""S3-M6 — cost models beyond KV, and the registry that selects one.

The property that matters most in this file is a *negative* one: the KV path must be
byte-identical before and after this milestone. `test_memory_kv_cost.py` and the M5b hardware
gate are the other half of that assertion; these tests cover the arithmetic that is new.
"""

from __future__ import annotations

import pytest

from spark.common.errors import ConfigurationError
from spark.common.units import Bytes, Tokens
from spark.memory.cost import (
    BatchWorkingSetCostModel,
    CostModelKind,
    resolve_cost_model,
)
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel

_TERMS = KVTerms(kv_bytes_per_token=Bytes(1_000), kv_seq_const_bytes=Bytes(100_000))


# -- the registry ---------------------------------------------------------------------------


def test_a_manifest_that_names_no_cost_model_is_priced_as_attention() -> None:
    """The one default in the module, and it is the conservative direction.

    Every manifest written before the field existed keeps its exact pricing, and a model that
    should have been priced as a batch is over-reserved rather than under-reserved.
    """
    assert isinstance(resolve_cost_model(None), TwoTermKVCostModel)


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        (CostModelKind.TWO_TERM_KV, TwoTermKVCostModel),
        (CostModelKind.BATCH_WORKING_SET, BatchWorkingSetCostModel),
    ],
)
def test_every_declared_kind_resolves_to_an_implementation(
    kind: CostModelKind, expected: type
) -> None:
    """**The day someone adds a member without a registry entry is what this catches.**

    A lookup that fell back to a default would price the new kind with arithmetic nobody chose
    for it, and it would do so silently — which is the failure mode the whole module exists to
    avoid.
    """
    assert isinstance(resolve_cost_model(kind), expected)


# -- where the constant lands, which is the whole difference --------------------------------


def test_the_two_models_agree_on_a_single_item() -> None:
    """At batch size one the choice is invisible, and that is a property worth pinning.

    It means selecting the wrong model cannot change the price of the smallest request, so a
    misconfiguration shows up as a capacity difference under load rather than as an immediate
    and confusing arithmetic error.
    """
    batch = BatchWorkingSetCostModel()
    kv = TwoTermKVCostModel()
    one = (Tokens(512),)

    assert int(batch.admit_estimate(_TERMS, one)) == int(kv.admit_estimate(_TERMS, one))


def test_the_batch_model_charges_its_constant_once() -> None:
    """The reason this model exists.

    A per-sequence constant multiplied by a batch of 512 passages reserves a fixed working set
    512 times. Against the genius's measured 120 MiB constant that is ~60 GB reserved for a
    model that will use a fraction of it, and admission would refuse traffic the device could
    comfortably serve.
    """
    sequences = tuple(Tokens(100) for _ in range(512))

    priced = int(BatchWorkingSetCostModel().admit_estimate(_TERMS, sequences))

    assert priced == 512 * 100 * 1_000 + 100_000


def test_the_kv_model_still_charges_its_constant_per_sequence() -> None:
    """**The regression guard.** S3-M6 must not have changed attention pricing.

    Twenty sessions of 2k tokens and one session of 40k carry the same linear term and differ
    by nineteen constants — the distinction the two-term model was built to make, and the one
    that would vanish if this milestone had generalised by flattening rather than by adding.
    """
    sequences = tuple(Tokens(100) for _ in range(512))

    priced = int(TwoTermKVCostModel().admit_estimate(_TERMS, sequences))

    assert priced == 512 * (100 * 1_000 + 100_000)


def test_an_empty_batch_reserves_nothing() -> None:
    """A request with no work in it should not reserve a working set for work that is absent."""
    assert int(BatchWorkingSetCostModel().admit_estimate(_TERMS, ())) == 0


# -- fail-closed, the same rule the KV model applies -----------------------------------------


def test_a_missing_linear_term_is_refused_rather_than_defaulted() -> None:
    """A default is a guess about how much memory to hand a process the runtime did not build,
    and guessing low is an out-of-memory kill that takes every other tenant's work with it."""
    spec = KVTerms(kv_bytes_per_token=Bytes(0), kv_seq_const_bytes=Bytes(1))

    with pytest.raises(ConfigurationError, match="kv_bytes_per_token"):
        BatchWorkingSetCostModel().admit_estimate(spec, (Tokens(1),))


def test_a_negative_constant_is_refused() -> None:
    spec = KVTerms(kv_bytes_per_token=Bytes(1), kv_seq_const_bytes=Bytes(-1))

    with pytest.raises(ConfigurationError, match="kv_seq_const_bytes"):
        BatchWorkingSetCostModel().sequence_bytes(spec, Tokens(1))


def test_a_negative_token_count_is_refused() -> None:
    with pytest.raises(ConfigurationError, match="n_tokens"):
        BatchWorkingSetCostModel().sequence_bytes(_TERMS, Tokens(-1))
