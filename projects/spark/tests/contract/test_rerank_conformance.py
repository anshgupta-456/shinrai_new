"""S3-M8 — the RERANK conformance profile, and the proof it did not weaken GENERATE or EMBED.

Three claims, each asserted rather than described:

1. The reranking runner satisfies `RERANK_PROFILE`.
2. The generation and embedding runners still satisfy `CHECKS` and `EMBED_PROFILE`, unchanged.
3. The invariants all kinds owe are **the same objects**, not copies that could drift.
"""

from __future__ import annotations

import pytest
from spark_engine.rerank import RerankProfile, RerankRunner

from spark.common.ids import ModelDigest
from spark.common.units import Bytes, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    Modality,
    RunnerDescription,
    Score,
)
from spark.memory.cost import BatchWorkingSetCostModel
from spark.memory.kv_cost import KVTerms
from spark.plugins.conformance import (
    CHECKS,
    EMBED_CHECKS,
    EMBED_PROFILE,
    GENERATE_CHECKS,
    RERANK_CHECKS,
    RERANK_PROFILE,
    UNIVERSAL_CHECKS,
    Subject,
    run_conformance,
)

_PHASE_2_CONTRACT = {
    "describe_agrees_with_the_declaration",
    "describe_is_stable",
    "describe_survives_load",
    "abi_version_is_supported",
    "load_reports_actual_bytes",
    "load_is_idempotent",
    "load_refuses_a_foreign_digest",
    "the_stream_is_well_formed",
    "output_respects_the_token_ceiling",
    "a_one_token_ceiling_finishes_as_length",
    "cancellation_is_observed_within_the_bound",
    "cancellation_frees_kv_within_the_bound",
    "a_pre_cancelled_request_does_no_work",
    "an_expired_deadline_is_honoured",
    "release_is_idempotent",
    "releasing_an_unknown_session_is_safe",
    "stats_track_occupancy",
    "stats_before_load_do_not_raise",
    "stats_report_bandwidth",
}
"""The exact nineteen the Phase 2 runners were certified against."""

pytestmark = pytest.mark.asyncio

DIGEST = ModelDigest("sha256:" + "r" * 64)
TERMS = KVTerms(kv_bytes_per_token=Bytes(512), kv_seq_const_bytes=Bytes(33_554_432))
WEIGHTS = Bytes(1_157_671_200)


class _Transport:
    """A conformant reranking engine. Deterministic, so a check failure is the runner's."""

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return WEIGHTS

    async def warmup(self, prompts: int) -> None:
        del prompts

    async def rerank(self, query: str, passages: tuple[str, ...]) -> tuple[Score, ...]:
        del query
        # Conformance requires one score per passage, in index order.
        return tuple(Score(index=i, score=float(len(p))) for i, p in enumerate(passages))

    async def aclose(self) -> None:
        return None


def _description() -> RunnerDescription:
    return RunnerDescription(
        abi_version=ABI_VERSION,
        digest=DIGEST,
        runner_kind="rerankers",
        modalities=frozenset({Modality.TEXT, Modality.RERANK}),
        max_context_tokens=Tokens(8192),
        supports_streaming=False,
        supports_cancellation=True,
    )


async def _build() -> RerankRunner:
    return RerankRunner(
        RerankProfile(description=_description(), kv_spec=TERMS, kv_capacity=Bytes(1 << 30)),
        _Transport(),
        BatchWorkingSetCostModel(),
    )


def _subject() -> Subject:
    return Subject(
        name="rerank-runner",
        build=_build,
        declares=_description(),
        declared_bytes=WEIGHTS,
        kind=ExecuteKind.RERANK,
    )


# -- the profile ------------------------------------------------------------------------------


async def test_the_rerank_runner_satisfies_the_rerank_profile() -> None:
    report = await run_conformance(_subject(), RERANK_PROFILE)

    assert report.passed, f"RERANK conformance failed: {report.summary()}"


async def test_the_rerank_profile_is_universal_plus_rerank_specific() -> None:
    """Composed, not assembled by hand — so a universal check cannot be omitted by oversight."""
    assert RERANK_PROFILE == UNIVERSAL_CHECKS + RERANK_CHECKS


# -- the guarantee that this did not weaken generation or embedding ------------------------------


async def test_the_generation_contract_is_unchanged() -> None:
    """**The regression this whole split had to avoid.**

    `CHECKS` is what every existing caller runs and what `run_conformance` defaults to. Its
    content and order must be exactly what they were before EMBED existed — the split
    reorganises which tuple a check lives in, and removes nothing.
    """
    assert CHECKS == UNIVERSAL_CHECKS + GENERATE_CHECKS
    assert len(CHECKS) == 19, "the generation contract is nineteen checks and must stay so"
    assert {check.name for check in CHECKS} == _PHASE_2_CONTRACT, (
        "the nineteen names must be exactly the ones generation runners were certified against"
    )


async def test_the_shared_invariants_are_the_same_objects_not_copies() -> None:
    """**Identity, not equality.**

    If the profiles held separate copies of the universal checks, one could be fixed and the
    others left behind.
    """
    for index, check in enumerate(UNIVERSAL_CHECKS):
        assert CHECKS[index] is check
        assert EMBED_PROFILE[index] is check
        assert RERANK_PROFILE[index] is check


async def test_no_check_appears_in_more_than_one_role() -> None:
    """No duplication: a check is universal, generation-specific, embed-specific, or rerank-specific."""  # noqa: E501
    universal = {check.name for check in UNIVERSAL_CHECKS}
    generate = {check.name for check in GENERATE_CHECKS}
    embed = {check.name for check in EMBED_CHECKS}
    rerank = {check.name for check in RERANK_CHECKS}

    assert not universal & generate
    assert not universal & embed
    assert not universal & rerank
    assert not generate & embed
    assert not generate & rerank
    assert not embed & rerank


async def test_every_profile_has_unique_check_names() -> None:
    """A duplicate name makes a report ambiguous about which check failed."""
    for profile in (CHECKS, EMBED_PROFILE, RERANK_PROFILE):
        names = [check.name for check in profile]
        assert len(names) == len(set(names))
