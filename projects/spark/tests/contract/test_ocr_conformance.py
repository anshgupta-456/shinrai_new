"""S3-M12 — the OCR conformance profile, and the proof it did not weaken the other three.

OCR was the only one of the four kinds shipped without an executable contract, and because it
returns through ``execute`` it *looked* covered by ``CHECKS`` while being unable to pass it. Two
real defects surfaced the moment the profile was written, and both were fixed in the runner
rather than accommodated here:

* it raised on cancellation where ``Chunk.finish`` is documented as the ABI's only completion
  signal, so a caller could not tell a cancelled extraction from a dead engine;
* it ignored ``ctx.deadline`` entirely, so a request with no budget left still ran a forward pass.

Four claims, each asserted rather than described:

1. The OCR runner satisfies `OCR_PROFILE`.
2. `OCR_PROFILE` is composed from the universal tuple, not assembled by hand.
3. Generation, embedding and reranking still satisfy their own profiles, unchanged.
4. The invariants all four kinds owe are **the same objects**, not copies that could drift.
"""

from __future__ import annotations

from typing import override

import pytest
from spark_engine.ocr import OcrProfile, OcrRunner

from spark.common.clock import SystemClock
from spark.common.ids import ModelDigest
from spark.common.units import Bytes, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    ExecuteKind,
    Modality,
    RunnerDescription,
)
from spark.memory.cost import BatchWorkingSetCostModel
from spark.memory.kv_cost import KVTerms
from spark.plugins.conformance import (
    CHECKS,
    EMBED_CHECKS,
    EMBED_PROFILE,
    GENERATE_CHECKS,
    OCR_CHECKS,
    OCR_PROFILE,
    RERANK_CHECKS,
    RERANK_PROFILE,
    UNIVERSAL_CHECKS,
    Subject,
    run_conformance,
)

pytestmark = pytest.mark.asyncio

DIGEST = ModelDigest("sha256:" + "0c" * 32)
TERMS = KVTerms(kv_bytes_per_token=Bytes(512), kv_seq_const_bytes=Bytes(33_554_432))
WEIGHTS = Bytes(1_157_671_200)


class _Transport:
    """A conformant extraction engine.

    Deterministic, so a check failure is the runner's — and **input-dependent**, because
    ``ocr_output_depends_on_the_input`` is the one check a constant stub must not pass. A fake
    that returned a fixed banner here would make that check assert nothing.
    """

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return WEIGHTS

    async def warmup(self, prompts: int) -> None:
        del prompts

    async def ocr(self, document: str, *, max_tokens: int = 64) -> str:
        del max_tokens
        return f"ocr chars={len(document)} head={document[:16]}"

    async def aclose(self) -> None:
        return None


def _description() -> RunnerDescription:
    return RunnerDescription(
        abi_version=ABI_VERSION,
        digest=DIGEST,
        runner_kind="ocr",
        modalities=frozenset({Modality.TEXT}),
        max_context_tokens=Tokens(8192),
        # It does not stream — the extraction is produced whole in one forward pass — and it
        # observes cancellation before that pass.
        supports_streaming=False,
        supports_cancellation=True,
    )


async def _build() -> OcrRunner:
    return OcrRunner(
        OcrProfile(description=_description(), kv_spec=TERMS, kv_capacity=Bytes(1 << 30)),
        _Transport(),
        BatchWorkingSetCostModel(),
        SystemClock(),
    )


def _subject() -> Subject:
    return Subject(
        name="ocr-runner",
        build=_build,
        declares=_description(),
        declared_bytes=WEIGHTS,
        kind=ExecuteKind.OCR,
    )


# -- the profile ------------------------------------------------------------------------------


async def test_the_ocr_runner_satisfies_the_ocr_profile() -> None:
    report = await run_conformance(_subject(), OCR_PROFILE)

    assert report.passed, f"OCR conformance failed: {report.summary()}"


async def test_the_ocr_profile_is_universal_plus_ocr_specific() -> None:
    """Composed, not assembled by hand — so a universal check cannot be omitted by oversight."""
    assert OCR_PROFILE == UNIVERSAL_CHECKS + OCR_CHECKS


async def test_the_ocr_profile_is_not_the_generation_profile() -> None:
    """**The reason OCR needed its own profile rather than reusing ``CHECKS``.**

    Both drive ``execute`` and read ``Chunk``, which is what made the gap easy to miss. But a
    token ceiling, a truncation reason and a mid-stream cancellation bound are all statements
    about an incremental output, and an extraction is produced whole. Asking OCR for them would
    not be strictness; it would be asking for a property the kind does not have.
    """
    generation_only = {check.name for check in GENERATE_CHECKS}
    ocr_only = {check.name for check in OCR_CHECKS}

    assert not generation_only & ocr_only
    assert "output_respects_the_token_ceiling" not in ocr_only
    assert "a_one_token_ceiling_finishes_as_length" not in ocr_only
    assert "cancellation_is_observed_within_the_bound" not in ocr_only


async def test_a_constant_extraction_fails_the_profile() -> None:
    """**Mutation-proof for the one check that cannot be satisfied structurally.**

    Every other OCR check is about the shape of the stream, and a stub returning a fixed banner
    passes all of them. `ocr_output_depends_on_the_input` is the only evidence in this suite that
    a model was consulted at all, so it has to be shown to actually fail when it should.
    """

    class _ConstantTransport(_Transport):
        @override
        async def ocr(self, document: str, *, max_tokens: int = 64) -> str:
            del document, max_tokens
            return "ocr: always the same"

    async def _build_constant() -> OcrRunner:
        return OcrRunner(
            OcrProfile(description=_description(), kv_spec=TERMS, kv_capacity=Bytes(1 << 30)),
            _ConstantTransport(),
            BatchWorkingSetCostModel(),
            SystemClock(),
        )

    report = await run_conformance(
        Subject(
            name="constant-ocr",
            build=_build_constant,
            declares=_description(),
            declared_bytes=WEIGHTS,
            kind=ExecuteKind.OCR,
        ),
        OCR_PROFILE,
    )

    failed = {result.check for result in report.failures}
    assert failed == {"ocr_output_depends_on_the_input"}, (
        "a constant extractor must fail exactly the input-dependence check and nothing else: "
        f"{report.summary()}"
    )


async def test_an_empty_extraction_fails_the_profile() -> None:
    """A runner completing with STOP and no text has made a claim about the document.

    Shown to fail rather than assumed to, for the same reason as above: the check is cheap to
    write in a way that never fires.
    """

    class _EmptyTransport(_Transport):
        @override
        async def ocr(self, document: str, *, max_tokens: int = 64) -> str:
            del document, max_tokens
            return ""

    async def _build_empty() -> OcrRunner:
        return OcrRunner(
            OcrProfile(description=_description(), kv_spec=TERMS, kv_capacity=Bytes(1 << 30)),
            _EmptyTransport(),
            BatchWorkingSetCostModel(),
            SystemClock(),
        )

    report = await run_conformance(
        Subject(
            name="empty-ocr",
            build=_build_empty,
            declares=_description(),
            declared_bytes=WEIGHTS,
            kind=ExecuteKind.OCR,
        ),
        OCR_PROFILE,
    )

    assert "ocr_returns_text" in {result.check for result in report.failures}


# -- the guarantee that this did not weaken the other three ------------------------------------


async def test_the_other_profiles_are_unchanged() -> None:
    """A fourth profile must reorganise nothing. Each stays universal plus its own tuple."""
    assert CHECKS == UNIVERSAL_CHECKS + GENERATE_CHECKS
    assert EMBED_PROFILE == UNIVERSAL_CHECKS + EMBED_CHECKS
    assert RERANK_PROFILE == UNIVERSAL_CHECKS + RERANK_CHECKS
    assert len(CHECKS) == 19, "the generation contract is nineteen checks and must stay so"


async def test_the_shared_invariants_are_the_same_objects_not_copies() -> None:
    """**Identity, not equality.**

    If the four profiles held separate copies of the universal checks, one could be fixed and the
    others left behind — and nothing would notice until a runner passed a suite that was quietly
    weaker than its siblings'.
    """
    for index, check in enumerate(UNIVERSAL_CHECKS):
        assert CHECKS[index] is check
        assert EMBED_PROFILE[index] is check
        assert RERANK_PROFILE[index] is check
        assert OCR_PROFILE[index] is check


async def test_no_check_appears_in_more_than_one_role() -> None:
    """A check is universal, or specific to exactly one kind."""
    roles = {
        "universal": {check.name for check in UNIVERSAL_CHECKS},
        "generate": {check.name for check in GENERATE_CHECKS},
        "embed": {check.name for check in EMBED_CHECKS},
        "rerank": {check.name for check in RERANK_CHECKS},
        "ocr": {check.name for check in OCR_CHECKS},
    }
    names = list(roles)
    for i, left in enumerate(names):
        for right in names[i + 1 :]:
            assert not roles[left] & roles[right], f"{left} and {right} share a check"


async def test_every_profile_has_unique_check_names() -> None:
    """A duplicate name makes a report ambiguous about which check failed."""
    for profile in (CHECKS, EMBED_PROFILE, RERANK_PROFILE, OCR_PROFILE):
        names = [check.name for check in profile]
        assert len(names) == len(set(names))
