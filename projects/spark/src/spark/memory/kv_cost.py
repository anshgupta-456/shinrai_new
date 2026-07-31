"""The two-term KV cost model, and the measurement it is validated against.

``bytes = n_tokens · kv_bytes_per_token + kv_seq_const_bytes``

Both terms are mandatory. Under interleaved sliding-window attention the global layers
cost is linear in sequence length while the local layers cost a fixed amount per
sequence — their window is bounded, so it does not grow. Pricing KV as a flat rate per
token, which the first architecture draft did, is wrong in both directions at once: it
over-counts a long sequence by roughly 2x and under-counts a 4k session by around 70 %,
and 4k sessions are the ones the product creates most of.

The constant is charged **per sequence**, which is why ``admit_estimate`` takes a tuple
of sequences rather than a total token count. Twenty sessions of 2k tokens and one
session of 40k tokens carry the same linear term and differ by 19 x 116 MB — 2.2 GB of
real memory that a total-tokens model cannot see.

The anchor in :mod:`spark.memory.kv_cost` constants is a live measurement, not an
estimate, and ``tests/unit/test_memory_kv_cost.py`` reproduces it. It is the only part
of the Phase 1 memory design with an external oracle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from spark.common.errors import ProtocolViolationError
from spark.common.units import Bytes, Tokens
from spark.interfaces.memory import KVSpec

# --------------------------------------------------------------------------------------
# The measurement anchor: a 26B-A4B iSWA model at q4_0 with q8_0 KV, measured 2026-06-07
# and recorded in spark-gpu-os.md §3.1. Deliberately unnamed here — the runtime carries no
# model-specific knowledge, and a family name in src/ is the first step towards a branch on
# one. These are terms a manifest supplies; this copy exists only to check the arithmetic.
#
# ⚠ SUPERSEDED AS A DESCRIPTION OF THE SHIPPED MODEL — KEPT AS AN ARITHMETIC FIXTURE.
#
# M5b weighed the real artefact on the H200 (2026-07-31) under the PRODUCTION KV flags,
# `-ctk q8_0 -ctv q4_0`, and got 13440 / 125829120 against the 21760 / 115964416 below. Two
# things differ and both matter: this anchor was taken at q8_0 for BOTH K and V, so it is not
# the same configuration; and the linear term below was solved assuming 8 kv heads, which the
# GGUF contradicts — the global layers that produce it run 2 kv heads at head_dim 512.
#
# So do not read these as the served model's terms. The shipped manifest under `models/` carries
# the measured pair and records how they were obtained — deliberately not named here, for the same
# reason the anchor above is not; `tests/architecture/test_no_model_specific_logic.py` catches a
# family name in this file, and it caught this comment on the first run. These
# constants stay because the cost model needs a fixed pair to verify its own arithmetic
# against, and because a residual that has been reproduced since June is a better regression
# fixture than one edited to match the newest measurement.
# --------------------------------------------------------------------------------------

ANCHOR_KV_BYTES_PER_TOKEN: Final = Bytes(21_760)
"""Linear term: ``2 * global_layers * n_kv_heads * head_dim * bytes_per_element``.
Solved against the measurement at ``n_kv_heads = 8``."""

ANCHOR_KV_SEQ_CONST_BYTES: Final = Bytes(115_964_416)
"""Constant term: the local layers' windows, 116 MB per sequence."""

ANCHOR_SEQUENCES: Final = 4
ANCHOR_TOKENS_PER_SEQUENCE: Final = Tokens(32_768)
"""Per sequence — the subtlety the anchor is usually misread on.

The measurement was taken at ``-c 131072 -np 4``, where ``-c`` is the *total* context
divided across four slots. Reading 131,072 as a per-sequence length computes 11.9 GB
against a measured 3.3 GB, and the error looks like a broken cost model rather than a
misread flag."""

ANCHOR_MEASURED_BYTES: Final = Bytes(3_300_000_000)
"""3.3 GB, measured live. The model computes 3.316 GB — a 0.5 % residual that is
allocator rounding, and the tolerance the test asserts."""

ANCHOR_TOLERANCE: Final = 0.01


@dataclass(frozen=True, slots=True)
class KVTerms:
    """A standalone :class:`KVSpec`.

    Exists so the cost model can be tested and used before ``models.manifest`` does —
    and so a caller with two numbers is not forced to fabricate a whole manifest.
    """

    kv_bytes_per_token: Bytes
    kv_seq_const_bytes: Bytes

    @classmethod
    def anchor(cls) -> KVTerms:
        """The measured anchor terms. For tests and for sizing arithmetic."""
        return cls(
            kv_bytes_per_token=ANCHOR_KV_BYTES_PER_TOKEN,
            kv_seq_const_bytes=ANCHOR_KV_SEQ_CONST_BYTES,
        )


class TwoTermKVCostModel:
    """The only cost model. Stateless, pure, and total on its declared domain.

    It has no fallback for a manifest missing a term. A default would be a guess about
    how much memory to hand a process the runtime did not build, and the failure mode of
    guessing low is an out-of-memory kill that takes every other tenant's work with it.
    """

    def sequence_bytes(self, spec: KVSpec, n_tokens: Tokens) -> Bytes:
        self._validate(spec)
        if n_tokens < 0:
            raise ProtocolViolationError(f"n_tokens must not be negative, got {n_tokens}")
        return Bytes(int(n_tokens) * int(spec.kv_bytes_per_token) + int(spec.kv_seq_const_bytes))

    def admit_estimate(self, spec: KVSpec, sequences: tuple[Tokens, ...]) -> Bytes:
        """Charge the constant once per sequence.

        Summing tokens first and calling ``sequence_bytes`` once would charge it once in
        total, which is the overcommit that many-small-session load produces.
        """
        return Bytes(sum(int(self.sequence_bytes(spec, tokens)) for tokens in sequences))

    def max_sequences(self, spec: KVSpec, pool: Bytes, n_tokens: Tokens) -> int:
        """How many equal-length sequences fit in a pool. Used for capacity reporting.

        Reported rather than used as an admission input: admission asks the budget
        manager for bytes and is told yes or no, and a caller that computes its own
        capacity has begun making the allocator's decision for it.
        """
        per_sequence = int(self.sequence_bytes(spec, n_tokens))
        return int(pool) // per_sequence if per_sequence > 0 else 0

    @staticmethod
    def _validate(spec: KVSpec) -> None:
        if spec.kv_bytes_per_token <= 0:
            raise ProtocolViolationError(
                "kv_bytes_per_token must be positive; a manifest without it cannot be priced"
            )
        if spec.kv_seq_const_bytes < 0:
            raise ProtocolViolationError("kv_seq_const_bytes must not be negative")


def anchor_total_bytes(model: TwoTermKVCostModel | None = None) -> Bytes:
    """What the model computes for the measured configuration.

    A named function rather than a literal in the test, so that the reproduction is
    callable from a sizing script and from the exit-gate check as well.
    """
    cost = model if model is not None else TwoTermKVCostModel()
    sequences = (ANCHOR_TOKENS_PER_SEQUENCE,) * ANCHOR_SEQUENCES
    return cost.admit_estimate(KVTerms.anchor(), sequences)


def anchor_residual(model: TwoTermKVCostModel | None = None) -> float:
    """Relative error against the measurement. Positive means the model is pessimistic."""
    computed = int(anchor_total_bytes(model))
    measured = int(ANCHOR_MEASURED_BYTES)
    return (computed - measured) / measured
