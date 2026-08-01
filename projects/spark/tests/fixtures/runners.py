"""Runners that behave, and runners that lie.

The interesting tests in ``models`` are about a runner disagreeing with its manifest, and a
runner that cannot disagree is useless for writing them. So every answer here is stated by the
test: what ``describe`` claims, how many bytes ``load`` reports, whether it fails at all.

Deliberately separate from ``spark.plugins.adapters.null``. The ``NullRunner`` that ships is
honest by construction — that is its job — and giving it knobs for lying would make the
production runner carry the test suite's requirements. This one is not importable from ``src``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, replace

from spark.common.context import RequestContext
from spark.common.errors import ProtocolViolationError
from spark.common.ids import ModelDigest, SessionId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis, Tokens
from spark.interfaces.runner import (
    ABI_VERSION,
    Chunk,
    EmbeddingResult,
    ExecuteRequest,
    FinishReason,
    LoadError,
    LoadFailure,
    LoadProfile,
    LoadResult,
    Modality,
    ReleaseReceipt,
    RerankResult,
    RunnerDescription,
    RunnerStats,
)

NULL_KIND = "null"
"""Matches ``RunnerKind.NULL`` in the manifest fixture. A literal rather than an import,
because a test asserting that the runner and the manifest agree must not be reading the
agreement from a single shared constant."""


def describe_as(
    digest: ModelDigest,
    *,
    abi: int = ABI_VERSION,
    kind: str = NULL_KIND,
    modalities: frozenset[Modality] = frozenset({Modality.TEXT, Modality.VISION}),
    max_context: int = 262_144,
    streaming: bool = True,
    cancellation: bool = True,
) -> RunnerDescription:
    """A description that agrees with the manifest fixture, until a test changes one field."""
    return RunnerDescription(
        abi_version=abi,
        digest=digest,
        runner_kind=kind,
        modalities=modalities,
        max_context_tokens=Tokens(max_context),
        supports_streaming=streaming,
        supports_cancellation=cancellation,
    )


@dataclass
class ScriptedRunner:
    """A ``ModelRunner`` whose behaviour is entirely dictated.

    Mutable and not frozen: several tests set ``actual_bytes`` after construction to express
    "this runner took more than it said it would", which is the shape of the over-run case.
    """

    digest: ModelDigest
    actual_bytes: Bytes
    description: RunnerDescription | None = None
    load_failure: LoadFailure | None = None
    load_ms: Millis = Millis(120)
    text: str = "phase-1-stub"
    loads: int = 0
    releases: list[SessionId] | None = None
    warmups: int = 0
    """How many warm-up prompts this runner was asked for, cumulative."""

    executions: list[ExecuteRequest] | None = None
    """Every request this runner was asked to execute, in order.

    Recorded rather than counted so a test can assert *what* was executed, not merely how
    often. Warm-up is the first consumer: `health.warmup_prompts` is a promise about work done
    before a user arrives, and a counter alone cannot distinguish that from work done for one."""

    def __post_init__(self) -> None:
        if self.description is None:
            self.description = describe_as(self.digest)
        if self.releases is None:
            self.releases = []
        if self.executions is None:
            self.executions = []

    def reported(self) -> RunnerDescription:
        assert self.description is not None
        return self.description

    async def describe(self) -> RunnerDescription:
        return self.reported()

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        self.loads += 1
        if self.load_failure is not None:
            return Err(LoadError(failure=self.load_failure, code=self.load_failure.value))
        del profile
        return Ok(
            LoadResult(
                description=self.reported(),
                actual_bytes=self.actual_bytes,
                load_ms=self.load_ms,
            )
        )

    async def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        del ctx
        assert self.executions is not None
        self.executions.append(req)
        yield Chunk(sequence=0, text=self.text, tokens=Tokens(1), finish=FinishReason.STOP)

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        """Refused: this runner serves a model that declares no embedding modality.

        Refused rather than answered with an empty result, per the ABI: a caller receiving no
        vectors and no error cannot tell "this model does not embed" from "this text embedded
        to nothing".
        """
        del req, ctx
        raise ProtocolViolationError("this runner does not implement embed")

    async def rerank(self, req: ExecuteRequest, ctx: RequestContext) -> RerankResult:
        """Refused: this runner serves a model that declares no rerank modality.

        Refused rather than answered with an empty result, per the ABI: a caller receiving no
        scores and no error cannot tell "this model does not rerank" from "nothing was relevant".
        """
        del req, ctx
        raise ProtocolViolationError("this runner does not implement rerank")

    async def warmup(self, prompts: int) -> None:
        """Recorded rather than performed, so a test can assert warm-up happened and how often."""
        self.warmups += prompts

    async def release(self, session: SessionId) -> ReleaseReceipt:
        assert self.releases is not None
        self.releases.append(session)
        return ReleaseReceipt(
            session=session, freed_bytes=Bytes(0), zeroized=True, released_at_ns=0
        )

    async def stats(self) -> RunnerStats:
        return RunnerStats(
            kv_bytes_used=Bytes(0),
            kv_bytes_capacity=Bytes(1),
            active_sequences=0,
            batch_width=0,
            step_latency_ms=Millis(0),
        )


def honest(digest: ModelDigest, declared: Bytes) -> ScriptedRunner:
    """Takes exactly what its manifest declared."""
    return ScriptedRunner(digest=digest, actual_bytes=declared)


def over_running(digest: ModelDigest, declared: Bytes, *, pct: float) -> ScriptedRunner:
    """Takes ``pct`` more than declared — the quarantine case from the design's exit gate."""
    return ScriptedRunner(
        digest=digest, actual_bytes=Bytes(int(int(declared) * (1.0 + pct / 100.0)))
    )


def misdescribing(digest: ModelDigest, declared: Bytes, **fields: object) -> ScriptedRunner:
    """Honest about bytes, wrong about itself."""
    runner = honest(digest, declared)
    runner.description = replace(runner.reported(), **fields)  # type: ignore[arg-type]
    return runner
