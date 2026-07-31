"""The runner ABI: exactly five methods, and the vocabulary they exchange.

Any implementation — vLLM, llama.cpp, CTranslate2, ONNX, or the ``NullRunner`` this
phase ships — is a valid runner if it passes ``plugins.conformance``. The runtime
contains no model-specific logic; everything it needs is declared in a manifest.

``ExecuteRequest`` is the one type in this codebase that legitimately carries user
content. It is deliberately not reachable from ``RequestContext``, so the logging and
metrics paths cannot see it even by accident.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

from spark.common.context import RequestContext
from spark.common.ids import LeaseId, ModelDigest, SessionId
from spark.common.result import Outcome
from spark.common.units import Bytes, Millis, Tokens

ABI_VERSION: Final = 2
"""Bumped for a breaking change to the runner method set.

A runner declaring a different version is refused at load rather than probed for
compatibility: a partially-compatible runner fails on some inputs, which is worse than
one that fails on all of them.

## v1 → v2, and why the Phase 3 design was wrong to promise otherwise

The Phase 3 design asserted that *"no ABI version bump is required by any milestone in this
phase"*, reasoning that ``ExecuteKind.EMBED`` and ``Modality.EMBEDDING`` were already frozen
vocabulary. That reasoning was incomplete: it checked what a caller could *ask for* and never
checked what a runner could *return*. :class:`Chunk` carries ``text``, and an embedding is a
vector — there was no field for the answer.

The claim was disproved by implementation review at S3-M7 and is corrected here rather than
worked around. Two additive methods:

* :meth:`ModelRunner.embed` — because an embedding result is **not** a streamed text increment
  and encoding one into ``Chunk.text`` would put a float array in the field the redaction layer
  treats as tenant text.
* :meth:`ModelRunner.warmup` — because ``ModelManager`` was hardcoding ``ExecuteKind.GENERATE``
  to warm every model, which is protocol-specific knowledge in a generic component.

**``Chunk``, ``execute`` and GENERATE semantics are unchanged.** The bump exists because the
*method set* grew, which is a breaking change for an implementation, not because anything a
generating runner already did now behaves differently.

Backward compatible for artefacts: ``Runtime.min_abi`` refuses a manifest requiring *more* than
this build implements, so every manifest written against v1 remains admissible under v2.
"""


class Modality(StrEnum):
    TEXT = "text"
    VISION = "vision"
    AUDIO = "audio"
    EMBEDDING = "embedding"
    RERANK = "rerank"


TEXT_ONLY: Final = frozenset({Modality.TEXT})


class Feature(StrEnum):
    """Behaviours a caller can require and a model can advertise.

    Here rather than beside the manifest schema because ``models`` and ``plugins`` are
    independent layers: the manifest *declares* features and the capability matcher
    *reads* them, so the vocabulary has to sit below both. A ``str`` would have kept the
    layering legal at the cost of the closed set, which is the part that makes an
    unrecognised feature a refusal instead of a silent mismatch.
    """

    CHAT = "chat"
    TOOLS = "tools"
    JSON_MODE = "json_mode"
    REASONING_BUDGET = "reasoning_budget"
    PREFIX_CACHE = "prefix_cache"
    STREAMING = "streaming"


class ExecuteKind(StrEnum):
    """What the runner is being asked to do.

    One enum rather than five endpoints, because scheduling, admission and memory
    accounting are identical across them; only the runner cares about the difference.
    """

    GENERATE = "generate"
    EMBED = "embed"
    RERANK = "rerank"
    TRANSCRIBE = "transcribe"
    OCR = "ocr"


class FinishReason(StrEnum):
    STOP = "stop"
    LENGTH = "length"
    CANCELLED = "cancelled"
    DEADLINE = "deadline"
    ERROR = "error"


class LoadFailure(StrEnum):
    MANIFEST_MISMATCH = "manifest_mismatch"
    """``describe()`` contradicted the manifest. The artifact is not what it claims."""

    INSUFFICIENT_MEMORY = "insufficient_memory"
    ARTIFACT_MISSING = "artifact_missing"
    ARTIFACT_CORRUPT = "artifact_corrupt"
    UNSUPPORTED_ABI = "unsupported_abi"
    TIMEOUT = "timeout"
    INTERNAL = "internal"


@dataclass(frozen=True, slots=True)
class RequiredCapabilities:
    """What a request needs. Matched against what a manifest declares.

    Expressed as needs rather than as a model name so that routing can be satisfied by
    any conforming runner, which is what makes a model swap invisible to callers.

    Every field defaults to "no requirement", so a caller states only what it actually
    depends on. The alternative — a required field per dimension — makes every caller
    assert things it does not care about, and an over-specified request is refused by a
    model that could have served it.
    """

    modalities: frozenset[Modality] = TEXT_ONLY
    min_context_tokens: Tokens = Tokens(0)
    needs_streaming: bool = False
    features: frozenset[Feature] = frozenset()

    language: str | None = None
    """A language *tag* — ``ja``, ``en-GB`` — never the text itself.

    Routing has to be able to refuse a Japanese request rather than serve it from an
    English-only model, and it must do so without reading the prompt. The tag is
    metadata the client states; matching it is why the manifest's ``languages`` field is
    mandatory and non-empty.
    """


@dataclass(frozen=True, slots=True)
class DeclaredCapabilities:
    """What a model offers: the manifest's routing surface, and nothing else.

    A projection rather than the manifest itself. ``models`` and ``plugins`` are
    independent layers, so the matcher cannot see a ``ModelManifest`` — and it should
    not want to: memory terms, health probes and residency policy are no business of a
    routing predicate, and a matcher holding the whole document would eventually consult
    one of them.
    """

    modalities: frozenset[Modality]
    features: frozenset[Feature]
    languages: frozenset[str]
    max_context_tokens: Tokens


@dataclass(frozen=True, slots=True)
class RunnerDescription:
    """A runner's self-report, checked against its manifest before it may serve."""

    abi_version: int
    digest: ModelDigest
    runner_kind: str
    modalities: frozenset[Modality]
    max_context_tokens: Tokens
    supports_streaming: bool
    supports_cancellation: bool


@dataclass(frozen=True, slots=True)
class LoadProfile:
    """Everything a runner needs to map weights, including its memory grant.

    The lease and fence travel with the load: a runner that resumes after its lease
    expired holds a stale fence and is refused, rather than writing into bytes that
    have since been granted to something else.
    """

    digest: ModelDigest
    max_context_tokens: Tokens
    kv_pool_bytes: Bytes
    lease: LeaseId
    fence: int
    engine_args: tuple[str, ...] = ()
    """The resolved engine invocation, already checked against ``policy.forbidden_flags``.

    A tuple rather than a mapping, and the difference is load-bearing. The gate intersects
    this with ``forbidden_flags``, which is a tuple of flag strings — ``--swa-full`` is a bare
    flag with no value, so a mapping has nowhere to put it, and argv order is meaningful to
    every engine that parses it. Carried here rather than assembled in the runner so the gate
    has something to gate: a runner that built its own argv could not be refused for building
    the wrong one."""

    # -- the manifest projection the runner needs to describe and price itself -------------
    #
    # Added when the first out-of-process runner was wired to a real engine, which is when the
    # gap became visible: the engine cannot read a manifest — the import contract forbids it,
    # and the design says a runner that could parse one would soon be interpreting it — but it
    # must still report a faithful description for reconciliation to compare, and price KV with
    # the same coefficients admission reserved against.
    #
    # Without these it could only invent them, and an invented `runner_kind` or `modalities`
    # would then be checked against the manifest by a reconciler comparing a guess to a fact.
    # They follow exactly the precedent `engine_args` set: a projection of the manifest,
    # resolved once on the side that owns it, carried across the boundary.
    #
    # All defaulted, so this is an additive ABI change: every existing construction and every
    # in-process runner keeps working untouched.

    runner_kind: str = ""
    """What the runner must report as its family, for reconciliation to check.

    Empty means "the runner already knows" — true of every in-process runner, whose profile is
    built by a composition root that has the manifest in hand."""

    modalities: tuple[Modality, ...] = ()
    """What the model can accept. Empty means the runner keeps whatever it was built with."""

    kv_bytes_per_token: Bytes = Bytes(0)
    kv_seq_const_bytes: Bytes = Bytes(0)
    """The two-term KV coefficients, from the manifest.

    Zero means "not supplied", and a runner that needs them and receives zero must refuse
    rather than substitute a default: pricing a sequence with coefficients that differ from the
    ones admission reserved against produces a ledger disagreeing with the allocator, which is
    the failure the single-cost-model rule exists to prevent."""


@dataclass(frozen=True, slots=True)
class LoadResult:
    description: RunnerDescription
    actual_bytes: Bytes
    """Measured, never copied from the manifest. Reconciliation depends on this being
    an observation rather than a restatement of the claim."""
    load_ms: Millis


@dataclass(frozen=True, slots=True)
class LoadError:
    failure: LoadFailure
    code: str
    """A stable identifier for the specific cause. Never a formatted message."""


@dataclass(frozen=True, slots=True)
class ExecuteRequest:
    """The one type that carries user content.

    Not a field of ``RequestContext``, never logged, never persisted, and discarded
    when the request completes. Runners receive it; nothing above them reads it.
    """

    kind: ExecuteKind
    model: ModelDigest
    session: SessionId
    prompt: str
    est_prompt_tokens: Tokens
    max_output_tokens: Tokens
    stop: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Chunk:
    """One streamed increment. ``finish`` is set on the final chunk only."""

    sequence: int
    text: str
    tokens: Tokens
    finish: FinishReason | None = None


@dataclass(frozen=True, slots=True)
class Embedding:
    """One embedding vector. **Deliberately not a** :class:`Chunk`.

    An embedding is not a streamed increment of anything: it is produced once, whole, and has
    no partial state a caller could render. Reusing ``Chunk`` would have meant carrying a float
    array in ``text`` — the field documented as streamed text and treated by the redaction layer
    as tenant content — while ``tokens`` and ``finish`` described nothing.

    ``index`` rather than ``sequence`` because there is no sequence: it is the position of this
    input in the request's batch, and it exists so a caller can reassemble results without
    relying on arrival order.
    """

    index: int
    vector: tuple[float, ...]
    tokens: Tokens
    """What the input cost to encode. Charged the same way prompt tokens are, so one accounting
    path covers both kinds rather than embeddings being invisible to the ledger."""


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    """Everything an ``EMBED`` execution returns.

    A whole result rather than an iterator, because there is nothing to stream: the vectors do
    not exist until the forward pass completes, so an ``AsyncIterator`` would promise
    incrementality the model cannot provide.
    """

    embeddings: tuple[Embedding, ...]
    dimensions: int
    """Asserted against the manifest at load, so a model that quietly changed dimension is
    caught before a caller stores vectors that will never match the ones beside them."""


@dataclass(frozen=True, slots=True)
class ReleaseReceipt:
    """The audit record that a sequence's memory actually went away."""

    session: SessionId
    freed_bytes: Bytes
    zeroized: bool
    released_at_ns: int


@dataclass(frozen=True, slots=True)
class RunnerStats:
    kv_bytes_used: Bytes
    kv_bytes_capacity: Bytes
    active_sequences: int
    batch_width: int
    step_latency_ms: Millis
    bandwidth_bytes_per_step: Bytes = Bytes(0)
    """Bytes re-read per decode step: KV traffic plus active weights.

    Contracted by the ABI table in ``spark-gpu-os.md`` §4.4 and never carried until now.
    Defaulted so the field is additive, and asserted non-zero by conformance so the default
    cannot quietly become the implementation."""

    @property
    def kv_saturated(self) -> bool:
        """A runner with no free KV is live but unable to serve.

        Readiness must be able to express that; conflating it with liveness is how a
        wedged process keeps receiving traffic.
        """
        return self.kv_bytes_used >= self.kv_bytes_capacity


class ModelRunner(Protocol):
    """The plugin ABI. Exactly five methods."""

    async def describe(self) -> RunnerDescription:
        """Echo capabilities. Must match the manifest or load is refused."""

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        """Map weights, warm up. MUST report actual_bytes, not the manifest's claim."""

    def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Stream results. MUST observe ``ctx.cancel`` within one decode step.

        Not ``async def``: it returns the iterator directly, so a caller can attach to
        the stream without first awaiting a coroutine that has already started work.
        Conformance tests the cancellation bound explicitly, because a runner that
        checks cancellation only between requests holds KV for a client that has gone.
        """

    async def embed(self, req: ExecuteRequest, ctx: RequestContext) -> EmbeddingResult:
        """Encode ``req.prompt``. **Additive in ABI v2; GENERATE is unaffected.**

        Separate from :meth:`execute` rather than a second shape it may return, because widening
        ``execute``'s return type would force every existing caller to narrow — which is exactly
        the alteration to GENERATE semantics this evolution was required to avoid.

        A runner whose model does not declare an embedding modality MUST refuse rather than
        return an empty result: a caller that receives no vectors and no error cannot tell
        "this model does not embed" from "this text embedded to nothing".
        """

    async def warmup(self, prompts: int) -> None:
        """Pay first-request costs before a user does. **Additive in ABI v2.**

        Owned by the runner — and below it the transport — because warming is protocol-specific:
        a generating engine warms by generating, an embedding engine by encoding. ``ModelManager``
        previously issued ``ExecuteKind.GENERATE`` for every model, which is knowledge a generic
        component should not have had and which would have sent a generate request to an
        embedding engine the moment one existed.

        MUST NOT raise. Warm-up is an optimisation; a model that loaded and reconciled is
        serviceable whether or not it warmed, and a runner that failed the load has already
        said so through :meth:`load`.
        """

    async def release(self, session: SessionId) -> ReleaseReceipt:
        """Free KV, zeroize, confirm. The receipt is the audit record."""

    async def stats(self) -> RunnerStats:
        """KV occupancy, batch width, step latency. Cheap enough to poll each tick."""
