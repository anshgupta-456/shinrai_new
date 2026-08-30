"""The ``shinrai.model/v1`` manifest: the entire contract for a model.

The runtime never introspects weights. Everything it needs in order to schedule, budget,
route and load a model is declared here, which is what makes adding a model a file drop
rather than a code change — and it is also why this file is the strictest in the codebase.

A manifest is a **memory-safety input**. It decides how many bytes the runtime will grant a
process it did not write. Three consequences follow, and each is enforced below rather than
left as a convention:

*Unknown fields are a failure.* Accepting them means silently ignoring the one field an
author added to constrain the model — a typo in ``weight_bytes`` would leave the runtime
budgeting against a value nobody wrote while the operator believes they set it.

*Numbers and flags are not coerced.* ``"15032385536"`` is a string, and ``"false"`` is a
non-empty string that is true in most languages' reckoning. Every scalar that governs
memory or behaviour is declared strict, so YAML's opinions about quoting cannot become the
runtime's opinions about bytes. Sequences and enum names are read as YAML writes them,
because a list is how a set is spelled in a document and that is structure, not coercion.

*Every rule fails closed.* An architecture mismatch, an absent KV term, a schema version
this build does not know: all refuse the model. A model that will not load is an operator
inconvenience; a model loaded on a wrong assumption is an out-of-memory kill that takes
every other tenant's work with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any, Final, Literal, override

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from yaml import YAMLError

from spark.common.ids import ModelDigest
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Tokens
from spark.observability.logging import get_logger
from spark.interfaces.plugin import ManifestError
from spark.interfaces.runner import ABI_VERSION, DeclaredCapabilities, Feature, Modality
from spark.memory.cost import CostModelKind

API_VERSION: Final = "shinrai.model/v1"
KIND: Final = "ModelPlugin"

MAX_MANIFEST_BYTES: Final = 64 * 1024
"""A manifest large enough to be a denial-of-service is refused unread. Real manifests are
around 2 KB; anything approaching this ceiling is not one."""

DIGEST_PREFIX: Final = "sha256:"
DIGEST_HEX_LENGTH: Final = 64
_HEX: Final = frozenset("0123456789abcdef")

type Count = Annotated[int, Field(gt=0, strict=True)]
type NonNegative = Annotated[int, Field(ge=0, strict=True)]
type Flag = Annotated[bool, Field(strict=True)]


class ManifestCode(StrEnum):
    """Why a manifest was refused, in a form an operator can act on without guessing.

    A stable code rather than a rendered message: the admin surface maps these to advice,
    and free text would make that mapping drift with every wording change.
    """

    TOO_LARGE = "manifest_too_large"
    NOT_YAML = "manifest_not_yaml"
    NOT_A_MAPPING = "manifest_not_a_mapping"
    UNSUPPORTED_API_VERSION = "unsupported_api_version"
    UNSUPPORTED_KIND = "unsupported_kind"
    UNKNOWN_FIELD = "unknown_field"
    MISSING_FIELD = "missing_field"
    WRONG_TYPE = "wrong_type"

    UNKNOWN_VALUE = "unknown_value"
    """A value outside a closed set — an architecture, runner or modality this build does
    not know. Distinct from ``wrong_type`` because the operator's next move is different:
    the field is spelled correctly and the vocabulary is the problem."""

    OUT_OF_RANGE = "out_of_range"
    INCONSISTENT = "internally_inconsistent"
    ABI_UNSUPPORTED = "abi_unsupported"
    ARCH_MISMATCH = "arch_mismatch"
    STATEFUL_MODEL = "stateful_model"
    DIGEST_MALFORMED = "digest_malformed"
    SCHEMA_VIOLATION = "schema_violation"
    """The fallback. Reached only if pydantic grows an error kind this module has not
    classified, which is why it is distinct from the specific codes rather than their
    default."""


class RunnerKind(StrEnum):
    """The runner families the ABI is known to be satisfiable by.

    A closed set, deliberately. ``CUSTOM`` is the escape hatch, but it must be written out,
    so that "we are running something this project has never seen" is a statement an
    operator made rather than the default reading of an unrecognised string.
    """

    VLLM = "vllm"
    LLAMACPP = "llamacpp"

    EMBEDDINGS = "embeddings"
    """An OpenAI-compatible ``/v1/embeddings`` server.

    A **vocabulary extension, not a new field** — Arch Rev §8.1 governs manifest fields, and this
    enum's own purpose is to name *"the runner families the ABI is known to be satisfiable by"*.
    ABI v2 made the ABI satisfiable by a runner that embeds, so the set that enumerates such
    families gains a member. Recorded for ratification alongside OAD-7 and OAD-9.

    Named for the **API** rather than the engine, exactly as ``llamacpp`` is not: llama.cpp, vLLM
    and text-embeddings-inference all serve this surface, and naming it after the protocol keeps
    a second engine from needing a third runner. `CUSTOM` would have been the alternative and is
    the wrong one — it means "something this project has never seen", and an embeddings server is
    something this project now knows exactly how to drive."""

    RERANK = "rerank"
    """A Jina/Cohere-compatible ``/v1/rerank`` cross-encoder server.

    A **vocabulary extension, not a new field**, on exactly the footing ``EMBEDDINGS`` was granted:
    this enum names *"the runner families the ABI is known to be satisfiable by"*, and ABI v3 made
    it satisfiable by a runner that scores. Ruled at the S3-M8 architecture review.

    Named for the **API**, like ``EMBEDDINGS`` and unlike ``LLAMACPP`` — llama.cpp, vLLM and
    text-embeddings-inference all serve this surface behind a ``--reranking`` flag, so naming it
    after the protocol keeps a second engine from needing a second runner. ``CUSTOM`` would mean
    "something this project has never seen", and a reranking server is something this project now
    knows exactly how to drive."""

    OCR = "ocr"
    """An OCR-shaped text extraction runner — S3-M12's third kind (architectural proof).

    A **vocabulary extension, not a new field**, on the same footing as ``EMBEDDINGS`` and
    ``RERANK``. ``ExecuteKind.OCR`` returns text, so it reuses ``ModelRunner.execute`` →
    ``Chunk`` and does **not** bump the ABI. Named for the capability rather than a product OCR
    engine: the gate proves discovery, admission, residency and hot-swap, not layout pipelines.
    """

    CTRANSLATE2 = "ctranslate2"
    PYTORCH = "pytorch"
    ONNX = "onnx"

    NULL = "null"
    """The Phase 1 runner. A real member rather than a test fixture: the load and residency
    paths cannot be exercised before there is an engine unless the runtime can carry a
    model that deliberately computes nothing."""

    CUSTOM = "custom"


class Architecture(StrEnum):
    ARM64 = "arm64"
    AMD64 = "amd64"


class Attention(StrEnum):
    FULL = "full"

    ISWA = "iswa"
    """Interleaved sliding-window attention. The reason the KV cost model has two terms:
    global layers grow with sequence length and local layers do not."""

    MLA = "mla"


class ResidencyTier(StrEnum):
    PINNED = "pinned"
    WARM = "warm"
    COLD = "cold"


class ResidencyClass(StrEnum):
    """Which residency ceiling a model counts against — Arch Rev §8.1, ruled in OAD-9.

    **Declared, never inferred.** The first implementation read `Modality.TEXT` and the second
    read `Feature.CHAT`, and both were correct only by coincidence of the models built so far:
    an embedding model consumes text, so the first would have refused it as a second LLM, and a
    future transcription model generates without holding conversational KV, so the second would
    have done the same. Inferring a **memory-safety** cap from a **routing** declaration means a
    model that changes what it advertises silently changes what it is allowed to do.
    """

    LLM = "llm"
    """Counts against ``max_llm_residents``. Feasibility B1 collapses the LLM tier to one engine
    because generative serving pins KV for the life of a conversation and its weights dominate
    the device."""

    AUXILIARY = "auxiliary"
    """Counts against ``max_non_llm_residents``. Bounded separately and far more loosely: these
    hold no conversational KV, and sharing the LLM ceiling would mean the plane could not host
    one beside the genius — which is the point of hosting them at all."""


class _Section(BaseModel):
    """Shared config for every manifest section."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class _RefusalError(ValueError):
    """A validator's own account of what it refused and why.

    Pydantic reports every ``ValueError`` a validator raises under one error kind, which
    would flatten "this build implements an older ABI" and "you wrote a duplicate language"
    into the same code. Carrying the code on the exception lets the rule that knows the
    consequence be the thing that names it, instead of a lookup table elsewhere guessing
    from the field path.

    ``path`` is empty for a single-field validator, because pydantic already knows which
    field it was validating. Only cross-section rules — which pydantic reports at the root —
    have to say where they were looking.
    """

    def __init__(self, message: str, *, code: ManifestCode, path: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.path = path


def _unique(value: tuple[object, ...]) -> tuple[object, ...]:
    # A repeated entry is a copy-paste error in a document that decides routing and
    # residency. Accepting it silently means routing on a set the author did not write.
    if len(set(value)) != len(value):
        raise _RefusalError("entries must be unique", code=ManifestCode.INCONSISTENT)
    return value


class Metadata(_Section):
    name: str = Field(min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    """Lowercase and punctuation only. The name reaches a filesystem path, a metric label
    and a log field; a name that needs quoting in any of them will be mangled by one."""

    version: str = Field(min_length=1, max_length=64)

    license: str = Field(min_length=1, max_length=128)
    """Required. Every model this project ships carries a license obligation, and the
    artifact describing the model is the one place it must not be lost."""

    producer: str = Field(min_length=1, max_length=256)

    family: str | None = Field(default=None, min_length=1, max_length=128)
    """Groups artifacts for eval-gating and human reporting. **Never read on a decision
    path** — Arch Rev §8.1 C3 is explicit about this, and an architecture test enforces it.
    Optional because not every manifest author can classify an artifact into a family, and
    refusing such a manifest would gate deployment on a label."""


class Runtime(_Section):
    runner: RunnerKind
    runner_image: str = Field(min_length=1, max_length=512)
    min_abi: Count
    arch: tuple[Architecture, ...] = Field(min_length=1)

    compute: tuple[str, ...] = ()
    """Compute capabilities such as ``sm_121``. Free-form because the vocabulary belongs to
    the hardware vendor, and an enum here would refuse next year's card."""

    tokenizer: str | None = Field(default=None, min_length=1, max_length=256)
    """The tokenizer the server loads for this model. Present so the desktop-side context
    budgeting can tokenize the same way the server does — Arch Rev §8.1 C3. Optional
    because the runtime does not consume it; the desktop client does, and a manifest
    used only server-side has no reason to carry one."""

    mmproj: str | None = Field(default=None, min_length=1, max_length=256)
    """Relative filename of the multimodal projector under the plugin directory.

    Optional. When set, the loader resolves it beside ``weights.gguf`` and the llamacpp
    argv receives ``--mmproj``. Closing the vision gap for Factory VLM / genius without
    putting a projector path in Python.
    """

    served_name: str | None = Field(default=None, min_length=1, max_length=128)
    """OpenAI-compatible ``--alias`` / served model id for clients that speak model names.

    Optional. The Spark residency alias (admin flip) may differ from the engine-facing
    served id that product HTTP clients already send — this field is the engine-facing id.
    """

    disable_thinking: bool = False
    """When true, llamacpp argv pins ``--reasoning-budget 0`` and chat-template kwargs that
    keep thinking off (Factory VLM correctness — empty content otherwise)."""

    _dedupe = field_validator("arch", "compute")(_unique)

    @field_validator("min_abi")
    @classmethod
    def _abi_is_implemented(cls, value: int) -> int:
        # Fail closed rather than probe for compatibility. A partially-compatible runner
        # fails on some inputs, which is far harder to diagnose than one that fails on all.
        if value > ABI_VERSION:
            raise _RefusalError(
                f"manifest requires runner ABI v{value}; this build implements v{ABI_VERSION}",
                code=ManifestCode.ABI_UNSUPPORTED,
            )
        return value


class SystemRole(StrEnum):
    """Whether the model has a system turn, or folds the system prompt into the first user one.

    Structural, not cosmetic. A model without a system turn that is handed one sees a token
    sequence it never saw in training, and the result is degraded output rather than an error.
    """

    NATIVE = "native"
    FOLDED = "folded"


class Turn(_Section):
    """How one conversational turn is framed for this model."""

    prefix: str = ""
    suffix: str = ""


class ChatTemplate(_Section):
    """The prompt framing a chat model expects, declared STRUCTURALLY.

    Spark serves ``/v1/generate``, a raw completion surface that applies no template, so
    something downstream has to know how a turn is framed. Until now that knowledge lived in
    the Core BE as a branch on the model's NAME — a substring test per known family, with a
    decline for anything unrecognised. Bind a role to a family outside that list and every
    affected surface stopped working, silently, by taking the decline branch.

    That is the same mistake the no-model-specific-logic test exists to prevent, one layer
    downstream of where the test could see it. The fix is not a longer list of families; it is
    to stop naming families at all.

    So this section carries the STRINGS, not a family label. A consumer concatenates
    ``prefix + content + suffix`` per turn and appends ``generation_prefix``; it never learns
    which model it is talking to, and a new family is a manifest field rather than a code
    change. Declaring a family LABEL here would merely have moved the lookup table into the
    consumer and kept the branch alive.

    ``system_role`` is separate because it is not a string but a STRUCTURAL fact: some models
    have no system turn at all, and the upstream template folds the system prompt into the
    first user turn. Inventing a system turn for such a model puts a token sequence in front of
    it that it never saw in training — output degrades rather than erroring, which is the worst
    failure available here.
    """

    user: Turn
    assistant: Turn
    system: Turn | None = None
    """The system turn's framing, when the model HAS one. Omit for ``system_role=folded``."""

    system_role: SystemRole
    generation_prefix: str = ""
    """Appended after the last turn to hand the floor to the model."""

    stop: tuple[str, ...] = ()
    """Sequences that end a generation. Empty means the model stops on its own EOS."""

    @model_validator(mode="after")
    def _system_turn_matches_role(self) -> "ChatTemplate":
        if self.system_role is SystemRole.NATIVE and self.system is None:
            raise _RefusalError(
                "system_role=native requires a system turn framing",
                code=ManifestCode.MISSING_FIELD,
                path="capabilities.chat_template.system",
            )
        if self.system_role is SystemRole.FOLDED and self.system is not None:
            raise _RefusalError(
                "system_role=folded means the system prompt joins the first user turn; a "
                "system framing would never be used",
                code=ManifestCode.INCONSISTENT,
                path="capabilities.chat_template.system",
            )
        return self


class Capabilities(_Section):
    modalities: tuple[Modality, ...] = Field(min_length=1)
    features: tuple[Feature, ...] = ()
    languages: tuple[str, ...] = Field(min_length=1)
    """Required and non-empty. A model that declares no language cannot be routed for a
    bilingual product, and defaulting to English would route Japanese work to it."""

    max_context: Count
    supports_chunked_prefill: Flag

    chat_template: ChatTemplate | None = None
    """Required when ``features`` includes ``chat`` — see model_post_init. Absent for
    embedding and rerank models, which are never prompted conversationally."""

    _dedupe = field_validator("modalities", "features", "languages")(_unique)


class ISWA(_Section):
    """The layer geometry behind the two-term KV model.

    Declared even though the cost model consumes only the two coefficients: those coefficients
    are opaque numbers, and without the geometry there is no way to distinguish a transcription
    error from a genuinely different model.

    **The unsuffixed pair describes the GLOBAL layers**, because those are the layers whose cost
    grows with sequence length and therefore the ones behind ``kv_bytes_per_token`` — the term
    the geometry is most useful for checking. ``local_*`` describes the sliding layers, whose
    bounded windows produce ``kv_seq_const_bytes``.

    ``local_*`` is optional and defaults to the global values, which is correct for the uniform
    case and is why adding it broke no existing manifest. It exists because a real one is not
    uniform: the 26B-A4B genius runs 5 global layers at 2 kv heads x 512 alongside 25 sliding
    layers at 8 kv heads x 256. Before these fields the schema could hold only one of those two
    facts, and the manifest silently held neither — it carried a uniform 62-layer geometry for a
    30-layer model, and nothing compared it to the artefact. Measured 2026-07-31; see that
    manifest for the GGUF fields and the dump command.
    """

    global_layers: Count
    local_layers: NonNegative
    n_kv_heads: Count
    head_dim: Count
    window: Count
    local_n_kv_heads: Count | None = None
    local_head_dim: Count | None = None

    @property
    def sliding_n_kv_heads(self) -> int:
        """The sliding layers' kv-head count, falling back to the global one when uniform."""
        return self.local_n_kv_heads if self.local_n_kv_heads is not None else self.n_kv_heads

    @property
    def sliding_head_dim(self) -> int:
        """The sliding layers' head dimension, falling back to the global one when uniform."""
        return self.local_head_dim if self.local_head_dim is not None else self.head_dim


type PositiveFloat = Annotated[float, Field(gt=0.0, strict=True)]


class Resources(_Section):
    quantization: str = Field(min_length=1, max_length=64)
    weight_bytes: Count

    kv_bytes_per_token: Count
    """The linear term. Required, with no default: a default is a guess about how much
    memory to grant a process the runtime did not build, and guessing low is a kill."""

    kv_seq_const_bytes: NonNegative
    """The constant term — the local windows, charged once per sequence. Required, and
    permitted to be zero because a full-attention model genuinely has none. Making the
    field optional instead would let an iSWA model omit it and under-count a 4k session by
    roughly 70 %, which is the session size the product creates most of."""

    attention: Attention
    activation_high_water_bytes: Count
    iswa: ISWA | None = None

    cost_model: CostModelKind | None = None
    """Which arithmetic prices this model. ``None`` means the attention default.

    ⚠ **Not among the four additive fields Arch Rev §8.1 approves — see OAD-7.** The argument
    for it: the alternative is inferring the cost model from `runner_kind` or from the declared
    modalities, and an inference is a branch on a manifest value, which §8.2 forbids outright.
    A field resolved by **registry lookup** is the same mechanism `runner_kind` already uses.
    Approving it is cheaper than the branch it prevents, but it is a documentation decision and
    it has not been made.

    Optional, and the default is the conservative one: a model that should have been priced as
    a batch is over-reserved rather than under-reserved. Every manifest written before this
    field existed keeps its exact pricing."""

    kv_element_bytes: PositiveFloat | None = None
    """Bytes per KV element when K and V share one type — Arch Rev §8.1 C1 / OAD-3.

    A rational rather than an integer because quantized KV packs sub-byte (q8_0 = 17/16).
    Optional: the geometry cross-check only runs when this field, or the ``kv_k`` /
    ``kv_v`` pair below, is present together with ``iswa``. Prefer the pair when K and V
    differ (production ``-ctk q8_0 -ctv q4_0``).
    """

    kv_k_element_bytes: PositiveFloat | None = None
    """Bytes per K-cache element. Pair with ``kv_v_element_bytes`` for the two-type formula."""

    kv_v_element_bytes: PositiveFloat | None = None
    """Bytes per V-cache element. Pair with ``kv_k_element_bytes`` for the two-type formula."""


class Policy(_Section):
    tier: ResidencyTier

    idle_timeout_s: NonNegative
    """Zero means never idles out, which is coherent only for a pinned model — checked
    across sections in :class:`ModelManifest`."""

    max_concurrent_sequences: Count
    max_context_per_session: Count

    max_batch_width: Count | None = None
    """The MoE latency lever — Arch Rev §8.1 C4. Caps the number of requests the engine
    dispatches in a single forward pass. Constrained ``≤ max_concurrent_sequences`` in
    :class:`ModelManifest`: dispatching more shapes than there are slots to hold them is
    not a configuration, it is an over-commit. Optional, because a model that does not
    declare it imposes no batch-width constraint and S3-M4 treats its absence as "use
    ``max_concurrent_sequences``"."""

    residency_class: ResidencyClass = ResidencyClass.LLM
    """Which ceiling this model counts against. **Defaults to the conservative direction.**

    An unclassified model counts against ``max_llm_residents``, which is 1 — so a forgotten
    declaration produces a **refusal** (``max_llm_residents_exceeded``, loud and discoverable)
    rather than a second LLM admitted onto a device sized for one. That is fail-closed in the
    sense AP-3 means it, and it preserves the behaviour of every manifest written before this
    field existed."""

    eviction_priority: NonNegative = 100
    """Pressure-eviction order among eligible WARM/COLD residents. Lower values leave first.
    PINNED and ``minimum_residency`` ignore this. Soft default — do not hard-code aggressive
    values in manifests without measured idle evidence."""

    load_priority: NonNegative = 100
    """Soft preference for cold-promotion order under contention (observability / future
    fairness). Admission still uses the existing budget + residency slot rules."""

    minimum_residency: bool = False
    """When true, refuse automatic idle and pressure eviction even if the tier is WARM/COLD.
    Distinct from PINNED: operator may still disable. Use sparingly — it shrinks the
    reclaimable dynamic budget."""

    forbidden_flags: tuple[str, ...] = ()
    """Enforced at load. ``--swa-full`` on an iSWA model silently promotes every local layer
    to a global one, multiplying KV by roughly six and making every budget computed from
    this manifest wrong in the direction that kills the box."""

    _dedupe = field_validator("forbidden_flags")(_unique)


class Health(_Section):
    readiness_probe: str = Field(min_length=1, max_length=256)

    warmup_prompts: NonNegative
    """How many shapes to warm before taking traffic. Zero is legal and means the first real
    request pays for graph capture, which is a choice worth being explicit about."""

    slo_p95_first_token_ms: Count


class Privacy(_Section):
    stateless: Flag
    writable_paths: tuple[str, ...] = ()
    """Paths the runner needs to write. Declared here so the set is reviewable, and audited
    by ``hostguard`` against the mounts that actually exist — a manifest cannot grant
    itself a writable path."""

    @field_validator("stateless")
    @classmethod
    def _stateless_is_mandatory(cls, value: bool) -> bool:  # noqa: FBT001 — a field validator
        # The field exists so that a stateful model is an explicit and refused declaration
        # rather than an omission nobody notices. Spark has nowhere to put state.
        if not value:
            raise _RefusalError(
                "a model declaring stateless=false cannot run on Spark: the compute plane "
                "has no durable storage to offer it",
                code=ManifestCode.STATEFUL_MODEL,
            )
        return value

    @field_validator("writable_paths")
    @classmethod
    def _paths_are_absolute(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        # A relative path is resolved against a working directory the manifest does not
        # control, so it cannot be audited against the mount table.
        offenders = [path for path in value if not path.startswith("/")]
        if offenders:
            raise _RefusalError(
                f"writable_paths must be absolute, got {offenders}",
                code=ManifestCode.INCONSISTENT,
            )
        return value


class ModelManifest(_Section):
    """The whole contract, parsed and frozen.

    Satisfies ``KVSpec`` structurally — the two KV terms are exposed as properties — so the
    cost model can price a manifest without ``interfaces`` ever learning that this class
    exists. That is the whole reason the memory protocols are declared structurally.
    """

    apiVersion: Literal["shinrai.model/v1"]  # noqa: N815 — the on-disk key, not our naming
    kind: Literal["ModelPlugin"]
    metadata: Metadata
    runtime: Runtime
    capabilities: Capabilities
    resources: Resources
    policy: Policy
    health: Health
    privacy: Privacy

    @property
    def kv_bytes_per_token(self) -> Bytes:
        return Bytes(self.resources.kv_bytes_per_token)

    @property
    def kv_seq_const_bytes(self) -> Bytes:
        return Bytes(self.resources.kv_seq_const_bytes)

    @property
    def weight_bytes(self) -> Bytes:
        return Bytes(self.resources.weight_bytes)

    @property
    def max_context_tokens(self) -> Tokens:
        return Tokens(self.capabilities.max_context)

    @property
    def streams(self) -> bool:
        """Whether the manifest sells streaming.

        A named property because reconciliation and routing both ask, and both would
        otherwise reach into ``capabilities.features`` and spell the membership test
        slightly differently.
        """
        return Feature.STREAMING in self.capabilities.features

    def declares(self) -> DeclaredCapabilities:
        """The routing surface, as the capability matcher consumes it.

        Sets rather than the manifest's tuples: order is meaningful in a document, where
        it is how a human reads a list, and meaningless to a subset test. Converting here
        means the matcher never has to, and cannot get it wrong twice.
        """
        return DeclaredCapabilities(
            modalities=frozenset(self.capabilities.modalities),
            features=frozenset(self.capabilities.features),
            languages=frozenset(self.capabilities.languages),
            max_context_tokens=self.max_context_tokens,
        )

    def supports(self, modality: Modality) -> bool:
        return modality in self.capabilities.modalities

    def runs_on(self, arch: Architecture) -> bool:
        """The architecture gate, called before any memory is reserved.

        Loading a model built for another architecture does not fail cleanly. It fails
        somewhere inside a vendor library, after the runtime has already committed bytes to
        the process and told the scheduler they are gone.
        """
        return arch in self.runtime.arch

    @override
    def model_post_init(self, context: object, /) -> None:
        """Cross-section rules, which no single field validator can see."""
        del context
        if self.policy.max_context_per_session > self.capabilities.max_context:
            raise _RefusalError(
                f"max_context_per_session ({self.policy.max_context_per_session}) exceeds "
                f"capabilities.max_context ({self.capabilities.max_context})",
                code=ManifestCode.INCONSISTENT,
                path="policy.max_context_per_session",
            )
        if self.resources.attention is Attention.ISWA and self.resources.iswa is None:
            raise _RefusalError(
                "attention=iswa requires resources.iswa: without the geometry there is no "
                "way to distinguish a mistyped KV coefficient from a different model",
                code=ManifestCode.MISSING_FIELD,
                path="resources.iswa",
            )
        if Feature.CHAT in self.capabilities.features and self.capabilities.chat_template is None:
            raise _RefusalError(
                "features includes chat but no chat_template is declared: /v1/generate applies "
                "no framing, so a consumer would have to guess it from the model name — the "
                "branch this field exists to delete",
                code=ManifestCode.MISSING_FIELD,
                path="capabilities.chat_template",
            )
        if Feature.CHAT not in self.capabilities.features and self.capabilities.chat_template is not None:
            raise _RefusalError(
                "chat_template is meaningless on a model that does not declare the chat feature",
                code=ManifestCode.INCONSISTENT,
                path="capabilities.chat_template",
            )
        if self.resources.attention is not Attention.ISWA and self.resources.iswa is not None:
            raise _RefusalError(
                f"resources.iswa is meaningless under attention={self.resources.attention}",
                code=ManifestCode.INCONSISTENT,
                path="resources.iswa",
            )
        if self.policy.idle_timeout_s == 0 and self.policy.tier is not ResidencyTier.PINNED:
            raise _RefusalError(
                "idle_timeout_s=0 means never evict, which only a pinned model may claim",
                code=ManifestCode.INCONSISTENT,
                path="policy.idle_timeout_s",
            )
        if (
            self.policy.max_batch_width is not None
            and self.policy.max_batch_width > self.policy.max_concurrent_sequences
        ):
            raise _RefusalError(
                f"max_batch_width ({self.policy.max_batch_width}) exceeds "
                f"max_concurrent_sequences ({self.policy.max_concurrent_sequences}); "
                f"dispatching more shapes than there are slots is an over-commit",
                code=ManifestCode.INCONSISTENT,
                path="policy.max_batch_width",
            )
        _refuse_partial_kv_element_pair(self.resources)
        check = geometry_cross_check(self.resources)
        if check is not None and check.residual_ratio > GEOMETRY_RESIDUAL_WARN_THRESHOLD:
            _log_geometry_residual(check)


# --------------------------------------------------------------------------------------
# OAD-3 — §8.3 geometry cross-check (warning only; never a refusal)
# --------------------------------------------------------------------------------------

GEOMETRY_RESIDUAL_WARN_THRESHOLD: Final[float] = 0.01
"""Promote to a refusal only after the linear-term residual is explained (OAD-3)."""

_LOG = get_logger("spark.models.manifest")


@dataclass(frozen=True, slots=True)
class GeometryCrossCheck:
    """Predicted vs declared ``kv_bytes_per_token`` under the OAD-3 formula."""

    predicted_bytes_per_token: float
    measured_bytes_per_token: int
    residual_ratio: float
    formula: Literal["two_type", "single_type"]


def _refuse_partial_kv_element_pair(resources: Resources) -> None:
    k = resources.kv_k_element_bytes
    v = resources.kv_v_element_bytes
    if (k is None) ^ (v is None):
        raise _RefusalError(
            "kv_k_element_bytes and kv_v_element_bytes must be set together "
            "(two-type geometry) or both omitted",
            code=ManifestCode.INCONSISTENT,
            path="resources.kv_k_element_bytes",
        )
    if k is not None and v is not None and resources.kv_element_bytes is not None:
        raise _RefusalError(
            "declare either kv_element_bytes (matched K/V type) or the kv_k/kv_v pair, not both",
            code=ManifestCode.INCONSISTENT,
            path="resources.kv_element_bytes",
        )


def predicted_kv_bytes_per_token(
    resources: Resources,
) -> tuple[float, Literal["two_type", "single_type"]] | None:
    """Recompute the linear KV coefficient from ISWA geometry + element sizes.

    Two-type (preferred): ``global * n_kv * head_dim * (k + v)``.
    Single-type fallback: ``global * n_kv * head_dim * 2 * kv_element_bytes``.
    Returns ``None`` when inputs for a check are absent.
    """
    iswa = resources.iswa
    if iswa is None:
        return None
    if resources.kv_k_element_bytes is not None and resources.kv_v_element_bytes is not None:
        predicted = (
            iswa.global_layers
            * iswa.n_kv_heads
            * iswa.head_dim
            * (resources.kv_k_element_bytes + resources.kv_v_element_bytes)
        )
        return predicted, "two_type"
    if resources.kv_element_bytes is not None:
        predicted = (
            iswa.global_layers
            * iswa.n_kv_heads
            * iswa.head_dim
            * 2.0
            * resources.kv_element_bytes
        )
        return predicted, "single_type"
    return None


def geometry_cross_check(resources: Resources) -> GeometryCrossCheck | None:
    """Compare geometry prediction to the declared linear term. Never refuses."""
    prediction = predicted_kv_bytes_per_token(resources)
    if prediction is None:
        return None
    predicted, formula = prediction
    measured = resources.kv_bytes_per_token
    if measured <= 0:
        return None
    residual = abs(predicted - measured) / measured
    return GeometryCrossCheck(
        predicted_bytes_per_token=predicted,
        measured_bytes_per_token=measured,
        residual_ratio=residual,
        formula=formula,
    )


def _log_geometry_residual(check: GeometryCrossCheck) -> None:
    _LOG.warning(
        "iswa_geometry_residual",
        residual_pct=round(check.residual_ratio * 100.0, 1),
        formula=check.formula,
        predicted=check.predicted_bytes_per_token,
        measured=check.measured_bytes_per_token,
        note=(
            "OAD-3: warning only until the unmodelled KV allocation is explained — "
            "then promote to refusal"
        ),
    )


def check_arch(
    manifest: ModelManifest, host: Architecture
) -> Outcome[ModelManifest, ManifestError]:
    """The gate the registry applies before a model becomes eligible.

    Separate from the schema because it is not a property of the document: the same manifest
    is valid on one machine and unloadable on another, and conflating "malformed" with "not
    for this host" would make a fleet-wide artifact look broken on the node that cannot run
    it.
    """
    if not manifest.runs_on(host):
        return Err(ManifestError(field_path="runtime.arch", code=ManifestCode.ARCH_MISMATCH))
    return Ok(manifest)


def validate_digest(digest: str) -> Outcome[ModelDigest, ManifestError]:
    """``sha256:`` followed by 64 lowercase hex characters. Nothing else is an identity.

    Not part of the schema, because the digest is not *in* the manifest — it is the content
    address of the artifact that contains it. Accepting a malformed one means accepting an
    artifact whose identity was never established, which makes the signature meaningless.
    """
    if not digest.startswith(DIGEST_PREFIX):
        return Err(ManifestError(field_path="digest", code=ManifestCode.DIGEST_MALFORMED))
    body = digest[len(DIGEST_PREFIX) :]
    if len(body) != DIGEST_HEX_LENGTH or not set(body) <= _HEX:
        return Err(ManifestError(field_path="digest", code=ManifestCode.DIGEST_MALFORMED))
    return Ok(ModelDigest(digest))


class ManifestParser:
    """A ``PluginValidator`` for ``shinrai.model/v1``. Parsing only — trust is elsewhere.

    Signature verification lives in ``models.registry`` because a parse failure and a trust
    failure are different events: the first is an authoring mistake, the second is a security
    incident. A caller that handles only one of them must not be able to conflate them by
    accident, and one method returning both would let it.
    """

    def __init__(self, *, max_bytes: int = MAX_MANIFEST_BYTES) -> None:
        self._max_bytes = max_bytes

    def parse(self, raw: bytes) -> Outcome[ModelManifest, ManifestError]:
        if len(raw) > self._max_bytes:
            # Refused unread. A YAML document can be small on disk and enormous once
            # expanded, so the size check has to precede the parser, not follow it.
            return Err(ManifestError(field_path="", code=ManifestCode.TOO_LARGE))

        try:
            # `safe_load` only. `yaml.load` constructs arbitrary Python objects, and this is
            # the boundary at which bytes the runtime did not author enter it.
            document = yaml.safe_load(raw)
        except (YAMLError, UnicodeDecodeError):
            return Err(ManifestError(field_path="", code=ManifestCode.NOT_YAML))

        if not isinstance(document, dict):
            return Err(ManifestError(field_path="", code=ManifestCode.NOT_A_MAPPING))

        envelope = _check_envelope(document)
        if envelope is not None:
            return Err(envelope)

        try:
            return Ok(ModelManifest.model_validate(document))
        except ValidationError as exc:
            return Err(_first_failure(exc))


def _check_envelope(document: dict[str, Any]) -> ManifestError | None:
    """Check ``apiVersion`` and ``kind`` before the schema.

    Pydantic would report a wrong ``apiVersion`` as one error among many, and the operator's
    actual problem — this file was written against a different schema version — would be
    buried under complaints about fields that moved between versions.
    """
    if document.get("apiVersion") != API_VERSION:
        return ManifestError(field_path="apiVersion", code=ManifestCode.UNSUPPORTED_API_VERSION)
    if document.get("kind") != KIND:
        return ManifestError(field_path="kind", code=ManifestCode.UNSUPPORTED_KIND)
    return None


_ERROR_KINDS: Final = {
    "extra_forbidden": ManifestCode.UNKNOWN_FIELD,
    "missing": ManifestCode.MISSING_FIELD,
}

_RANGE_KINDS: Final = frozenset(
    {
        "greater_than",
        "greater_than_equal",
        "less_than",
        "less_than_equal",
        "too_short",
        "too_long",
        "string_pattern_mismatch",
    }
)

_CLOSED_SET_KINDS: Final = frozenset({"enum", "literal_error"})


def _first_failure(exc: ValidationError) -> ManifestError:
    """Report one error, located precisely.

    One rather than all: a manifest with fourteen errors is almost always a manifest written
    against a different schema version, and a wall of messages is less actionable than the
    first field path. The path is what an author needs in order to fix it without guessing.
    """
    first = _most_explanatory(exc.errors())
    path = ".".join(str(part) for part in first["loc"])
    kind = str(first["type"])

    refusal = _refusal_in(first)
    if refusal is not None:
        return ManifestError(field_path=refusal.path or path, code=refusal.code)
    if kind in _ERROR_KINDS:
        return ManifestError(field_path=path, code=_ERROR_KINDS[kind])
    if kind in _RANGE_KINDS:
        return ManifestError(field_path=path, code=ManifestCode.OUT_OF_RANGE)
    if kind in _CLOSED_SET_KINDS:
        return ManifestError(field_path=path, code=ManifestCode.UNKNOWN_VALUE)
    if kind.endswith(("_type", "_parsing")):
        return ManifestError(field_path=path, code=ManifestCode.WRONG_TYPE)
    return ManifestError(field_path=path, code=ManifestCode.SCHEMA_VIOLATION)


def _most_explanatory(errors: list[Any]) -> Any:
    """Prefer an unknown field over anything else pydantic reported alongside it.

    A typo produces two errors — ``weights_bytes`` is unrecognised *and* ``weight_bytes`` is
    missing — and pydantic reports the missing one first, because it walks the declared
    fields before the leftovers. Reporting that order sends the author to a field they did
    not write and never mentions the one they did. The unknown field is the cause; the
    missing field is its shadow.
    """
    for error in errors:
        if str(error["type"]) == "extra_forbidden":
            return error
    return errors[0]


def _refusal_in(error: Any) -> _RefusalError | None:
    """Recover the exception a validator raised, if it was one of ours.

    Pydantic keeps the original under ``ctx["error"]``, which is the only way to get back the
    code the rule chose. Reading it defensively: this is an internal detail of the library,
    and if a future version stops providing it the classification degrades to the generic
    kinds rather than raising inside the error path.
    """
    candidate = error.get("ctx", {}).get("error") if isinstance(error.get("ctx"), dict) else None
    return candidate if isinstance(candidate, _RefusalError) else None
