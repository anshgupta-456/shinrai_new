"""Cost models beyond KV, and the registry that selects one from a manifest.

## Why this is a registry and not a new interface

:class:`~spark.interfaces.memory.KVCostModel` is already the right shape — *"pure arithmetic
over a manifest"*, two methods, no GPU. What did not exist is a way for a manifest to say
**which** arithmetic applies to it. Adding a second protocol above the first would have been
churn: the frozen ABI would gain a type that differs from the one it has by nothing.

So the protocol is unchanged and this module supplies the choice.

## Why a second implementation is needed at all

:class:`~spark.memory.kv_cost.TwoTermKVCostModel` charges its constant **once per sequence**,
and that is correct for attention: the constant is the interleaved sliding window, one window
per conversation, held for as long as the conversation lives.

A model that computes embeddings has no conversation. Given a batch of passages it holds one
working set for the duration of one request and then releases all of it. Charging a per-sequence
constant there multiplies a fixed cost by the batch size — at 512 passages against a 120 MiB
constant that is 60 GB of memory reserved against a model that will use a fraction of it, and
admission would refuse traffic the device could serve.

The linear term still applies: bytes scale with tokens either way.

!!! danger "Coefficients are measured, never solved"
    Both terms of every cost model are manifest fields, and M5b is the reason: the solved KV
    anchors were 62 % high on one term and 8 % low on the other, and the error flipped sign with
    session mix. A cost model added here without weighing its coefficients on the device
    reproduces exactly that defect in a new place.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

from spark.common.errors import ConfigurationError
from spark.common.units import Bytes, Tokens
from spark.interfaces.memory import KVCostModel, KVSpec
from spark.memory.kv_cost import TwoTermKVCostModel

COMPONENT: Final = "memory.cost"


class CostModelKind(StrEnum):
    """The cost models this build knows how to price with.

    A closed set, for the same reason ``RunnerKind`` is one: an unrecognised name must be a
    refusal at parse time, not a silent fallback to whichever model happened to be the default.
    A manifest priced by the wrong arithmetic is admitted against memory that does not exist.
    """

    TWO_TERM_KV = "two_term_kv"
    """Attention. The constant is a per-sequence sliding window."""

    BATCH_WORKING_SET = "batch_working_set"
    """Non-attention batch work — embeddings, reranking. The constant is per request."""


class BatchWorkingSetCostModel:
    """For runners that hold one working set per request rather than one per sequence.

    The only difference from the two-term model is where the constant lands, and it is the
    whole difference: :meth:`admit_estimate` charges it **once for the batch**, not once per
    item. Everything else — the linear term, the validation, the refusal to guess at a missing
    term — is identical, deliberately, so that the two models cannot drift apart in the parts
    they should share.
    """

    def sequence_bytes(self, spec: KVSpec, n_tokens: Tokens) -> Bytes:
        """One item's share of the batch, plus the batch constant.

        Identical to the two-term model for a single item, which is what makes a one-item
        request cost the same under either and keeps the choice invisible at batch size 1.
        """
        _validate(spec)
        if n_tokens < 0:
            raise ConfigurationError(f"n_tokens must not be negative, got {n_tokens}")
        return Bytes(int(n_tokens) * int(spec.kv_bytes_per_token) + int(spec.kv_seq_const_bytes))

    def admit_estimate(self, spec: KVSpec, sequences: tuple[Tokens, ...]) -> Bytes:
        """Linear over every item, constant **once**.

        The empty batch costs nothing rather than costing the constant: a request with no work
        in it should not reserve a working set for work that is not there.
        """
        _validate(spec)
        if not sequences:
            return Bytes(0)
        total_tokens = sum(int(tokens) for tokens in sequences)
        if total_tokens < 0:
            raise ConfigurationError("n_tokens must not be negative")
        return Bytes(total_tokens * int(spec.kv_bytes_per_token) + int(spec.kv_seq_const_bytes))


def _validate(spec: KVSpec) -> None:
    """The same fail-closed rule the KV model applies, for the same reason.

    A default would be a guess about how much memory to hand a process the runtime did not
    build, and guessing low is an out-of-memory kill that takes every other tenant's work.
    """
    if spec.kv_bytes_per_token <= 0:
        raise ConfigurationError(
            "kv_bytes_per_token must be positive; a manifest without it cannot be priced"
        )
    if spec.kv_seq_const_bytes < 0:
        raise ConfigurationError("kv_seq_const_bytes must not be negative")


_REGISTRY: Final[dict[CostModelKind, KVCostModel]] = {
    CostModelKind.TWO_TERM_KV: TwoTermKVCostModel(),
    CostModelKind.BATCH_WORKING_SET: BatchWorkingSetCostModel(),
}


def resolve_cost_model(kind: CostModelKind | None) -> KVCostModel:
    """The cost model a manifest selected, or the attention default when it selected none.

    ``None`` maps to :class:`~spark.memory.kv_cost.TwoTermKVCostModel` so that every manifest
    written before this field existed keeps its exact pricing. That is the one default in this
    module, and it is safe because it is the *conservative* one: it charges the constant per
    sequence, so a model that should have been priced as a batch is over-reserved rather than
    under-reserved.

    An unknown kind cannot reach here — ``CostModelKind`` is closed and the manifest parser
    refuses a value outside it — but the lookup fails loudly rather than falling back, because
    the day someone adds a member without a registry entry is the day a silent default would
    price it wrong.
    """
    if kind is None:
        return _REGISTRY[CostModelKind.TWO_TERM_KV]
    model = _REGISTRY.get(kind)
    if model is None:
        raise ConfigurationError(f"no cost model is registered for {kind!r}")
    return model
