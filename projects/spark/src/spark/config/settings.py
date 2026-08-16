"""The typed configuration root.

Every setting the runtime has is here, validated once at startup and frozen. Nothing
re-reads configuration at request time: a value that can change under a running
scheduler makes its decisions unexplainable after the fact.

``extra="forbid"`` throughout is deliberate. A mistyped ``SPARK_MEMROY__RESERVE_BYTES``
must be a boot failure, not a silently-ignored setting that leaves the reserve at its
default while an operator believes they raised it.
"""

from __future__ import annotations

import sys
from enum import StrEnum
from ipaddress import IPv4Address
from pathlib import Path
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from spark.common.context import WorkloadClass
from spark.common.ids import ModelAlias
from spark.config.profiles import Environment

type Port = Annotated[int, Field(ge=1, le=65535)]
type PositiveInt = Annotated[int, Field(gt=0)]
type NonNegativeInt = Annotated[int, Field(ge=0)]
type Percent = Annotated[float, Field(ge=0.0, le=100.0)]

OVERRUN_TOLERANCE_DEFAULT: Final = 5.0
"""A runner may exceed its declared footprint by this much before quarantine.

Zero would quarantine on allocator rounding; a large margin would make declarations
meaningless, since admission decisions are computed from them.
"""

TENANT_SHARE_DEFAULT: Final = 60.0
"""A single tenant may hold a majority of the KV pool, but not all of it.

A tenant is a desktop. One desktop opening long sessions until the pool is full does not
fail — it succeeds, and every other desktop is refused from then on. A majority share
leaves a lone user on an idle machine unthrottled while guaranteeing the second one a
foothold.
"""


class _Frozen(BaseModel):
    """Shared config for every settings section."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class IdentityMode(StrEnum):
    FAKE = "fake"
    """In-memory identity for tests. Refused outside the testing profile."""

    TOKEN = "token"  # noqa: S105 — a mode name, not a credential
    MUTUAL_TLS = "mutual_tls"

    @property
    def is_fake(self) -> bool:
        return self is IdentityMode.FAKE

    @property
    def is_mutual_tls(self) -> bool:
        return self is IdentityMode.MUTUAL_TLS


class LogLevel(StrEnum):
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class LogFormat(StrEnum):
    CONSOLE = "console"
    JSON = "json"

    @property
    def is_json(self) -> bool:
        return self is LogFormat.JSON


class ServerSettings(_Frozen):
    host: IPvAnyAddress = IPv4Address("127.0.0.1")
    """Loopback by default. Binding a compute plane to a public interface is an
    explicit decision, so it must be spelled out rather than inherited."""

    gateway_port: Port = 8900
    admin_port: Port = 8901
    metrics_port: Port = 8902
    request_timeout_ms: PositiveInt = 30_000
    max_body_bytes: PositiveInt = 32 * 1024 * 1024
    max_inflight_requests: PositiveInt = 256
    shutdown_grace_ms: PositiveInt = 10_000
    """The deadline handed to ``Component.stop``. Bounded so a restart cannot hang."""

    @model_validator(mode="after")
    def _ports_are_distinct(self) -> ServerSettings:
        ports = (self.gateway_port, self.admin_port, self.metrics_port)
        if len(set(ports)) != len(ports):
            raise ValueError(f"gateway, admin and metrics ports must differ, got {ports}")
        return self


class MemorySettings(_Frozen):
    total_device_bytes: PositiveInt
    """No default: the number is hardware-specific, and a wrong guess is either a
    wasted machine or an out-of-memory kill."""

    reserve_bytes: PositiveInt
    """Never allocated. Fragmentation, allocator overhead and the cost of failing
    gracefully all come out of this."""

    kv_pool_bytes: PositiveInt

    weights_pool_bytes: PositiveInt | None = None
    """Ceiling for model weights across every declared tier, resident or not.

    ``None`` means "no dedicated ceiling", which is the Phase 1 behaviour: weights are
    bounded only by what is allocatable. That was defensible while nothing loaded. It
    stops being defensible in Phase 2 for a reason that is easy to miss — the engine
    pre-allocates its KV pool at startup and never gives it back (feasibility review
    B8), so a warm or on-demand model that loads *later* can only fit if its bytes were
    withheld from the pool *earlier*. A ceiling here is how they are withheld.

    Required in production, asserted in ``profiles.py`` rather than defaulted, because a
    default would be a guess at how much memory to keep in reserve for models this
    deployment may not even have.
    """

    activation_pool_bytes: PositiveInt | None = None
    """Ceiling for activation and prefill workspace, plus runner process overhead.

    Same ``None`` semantics and the same reason for existing. Activation is transient
    per request but its *high-water* mark is not: a chunked prefill at maximum width
    holds it, and the pool has to still be there when it does.
    """

    lease_ttl_ms: PositiveInt = 60_000
    kv_session_ttl_ms: PositiveInt = 900_000
    """15 minutes, hard. An unreleased sequence is how a stateless server accumulates
    state, so the ceiling is a correctness control rather than a tuning knob."""

    max_leases: PositiveInt = 4_096
    overrun_tolerance_pct: Percent = OVERRUN_TOLERANCE_DEFAULT

    max_tenant_share_pct: Annotated[float, Field(gt=0.0, le=100.0)] = TENANT_SHARE_DEFAULT
    """The largest share of the KV pool one tenant may hold.

    Strictly positive: a zero share would deny every request, which is a boot-time
    misconfiguration masquerading as a capacity problem at runtime.
    """

    external_reserved_bytes: NonNegativeInt = 0
    """CONFIGURED bytes reserved for GPU work Spark does not manage (OCR, sibling jobs).

    Reduces allocatable alongside ``reserve_bytes``. Default 0. Set when a service-owned
    GPU process co-resides on the Spark device so admission stays inside the managed budget.
    """

    physical_hbm_bytes: PositiveInt | None = None
    """Optional physical HBM size for status only. ``None`` = UNAVAILABLE (never invent NVML)."""

    @model_validator(mode="after")
    def _budget_fits(self) -> MemorySettings:
        """Every declared ceiling must fit inside the device, together.

        Previously this checked ``reserve + kv_pool`` alone, which is the sum of the two
        regions that cannot grow. The regions that *can* — weights and activation — were
        unbounded, so a configuration could satisfy this check and still describe a
        machine that runs out of memory the first time a second model loads. Summing
        every declared ceiling is the difference between a budget and two of its lines.

        Undeclared pools are omitted rather than assumed zero. ``None`` means "bounded
        by whatever is allocatable", so including it as zero would report that a
        deployment fits when nothing has been said about the part that does not.
        """
        declared = {
            "reserve": self.reserve_bytes,
            "kv_pool": self.kv_pool_bytes,
            "weights_pool": self.weights_pool_bytes,
            "activation_pool": self.activation_pool_bytes,
            "external_reserved": self.external_reserved_bytes or None,
        }
        committed = sum(value for value in declared.values() if value is not None)
        if committed > self.total_device_bytes:
            itemised = ", ".join(
                f"{name} ({value})" for name, value in declared.items() if value is not None
            )
            raise ValueError(
                f"{itemised} sum to {committed}, which exceeds total "
                f"device ({self.total_device_bytes})"
            )
        return self

    @property
    def allocatable_bytes(self) -> int:
        """What the budget manager may hand out. Total minus reserve and external carve-out."""
        return self.total_device_bytes - self.reserve_bytes - self.external_reserved_bytes

    @property
    def unallocated_bytes(self) -> int:
        """Device memory no pool has claimed.

        Distinct from ``reserve_bytes``, and the distinction matters: the reserve exists
        to absorb fragmentation and to make failure a denial instead of a kill, whereas
        this is simply memory nobody has budgeted yet. Holding some of it deliberately is
        how a deployment survives the first real measurement of activation high-water
        coming in above the estimate.
        """
        claimed = self.reserve_bytes + self.kv_pool_bytes + self.external_reserved_bytes
        claimed += self.weights_pool_bytes or 0
        claimed += self.activation_pool_bytes or 0
        return self.total_device_bytes - claimed


class FairnessSettings(_Frozen):
    bucket_capacity: PositiveInt
    """Burst allowance, in prefill-cost units. A tenant idle for a while may spend
    this at once, which is what makes an interactive burst feel fast."""

    refill_per_second: PositiveInt
    """Sustained rate. Sets the steady-state share a single tenant can hold."""


class SchedulerSettings(_Frozen):
    tick_interval_ms: PositiveInt = 10
    queue_depth: dict[WorkloadClass, PositiveInt]
    fairness: FairnessSettings
    admission_timeout_ms: PositiveInt = 200
    max_requests_per_tick: PositiveInt = 16
    max_prefill_tokens_per_tick: PositiveInt = 32_768
    max_cost_per_tick: PositiveInt = 32_768

    @model_validator(mode="after")
    def _every_workload_class_has_a_queue(self) -> SchedulerSettings:
        missing = sorted(c.value for c in WorkloadClass if c not in self.queue_depth)
        if missing:
            # Fail closed: a class with no configured queue would otherwise be
            # unroutable at the first request of that kind, in production.
            raise ValueError(f"queue_depth missing entries for: {', '.join(missing)}")
        return self


class PluginSourceKind(StrEnum):
    """The plugin sources this build knows.

    Closed, like every other vocabulary that decides what gets loaded: an unrecognised source
    must be a refusal at configuration time, not a silent fallback to whichever one happened to
    be the default."""

    FILESYSTEM = "filesystem"
    OCI = "oci"


class ModelSettings(_Frozen):
    registry_root: Path

    source_kind: PluginSourceKind = PluginSourceKind.FILESYSTEM
    """Where manifests come from. The schema and the ABI are identical under every source.

    Defaults to the filesystem, which is the Phase 1 answer and the one every existing
    deployment already uses. An OCI layout is how an artifact reaches an air-gapped site, so
    the choice is per-deployment rather than per-build."""
    require_signatures: bool = True
    max_manifest_bytes: PositiveInt = 64 * 1024
    """A manifest large enough to be a denial-of-service is refused unread."""

    autoload_aliases: tuple[ModelAlias, ...] = ()
    """Boot-time promote for **already-bound** aliases only (never invent unknown names).

    Empty by default. H200 B1 still uses admin flip in bring-up; request-path
    ``ensure_ready`` remains the request seam. Bound-but-ABSENT aliases listed here
    are enabled during ``ModelManager.start`` after registry scan.
    """

    max_llm_residents: PositiveInt = 1
    """B1's single-engine topology. Stated here rather than assumed in the manager so that a
    deployment which genuinely has two devices can say so, and everyone else cannot drift."""

    max_non_llm_residents: NonNegativeInt = 4
    """Embedding, reranking and similar residents, bounded separately from LLMs. They hold no
    conversational KV and their weights are small, so sharing the LLM cap would mean the plane
    could not host one beside the genius — which is the point of hosting them at all."""

    eviction_tick_ms: PositiveInt = 5_000

    eviction_enabled: bool = True
    """**On here, off in `ManagerPolicy`.** This is the deployment default; the manager's own
    default is off so that constructing one directly — a test path — reproduces Phase 2
    behaviour exactly. The disagreement is deliberate and `test_bootstrap_container.py` asserts
    this value reaches the manager, so it is a stated arrangement rather than a drift."""

    request_path_residency: bool = True
    """B2: when true, inference routes call ``ModelManager.ensure_ready(alias)`` before
    admission so a bound but non-resident alias is promoted through the existing enable
    path (single-flight under the manager lock). Unknown aliases still fail closed."""

    reload_on_engine_recover: bool = True
    """B7: after a supervised engine restart, re-enable digests that were READY before
    the loss. Does **not** resume interrupted requests (WR sticky law). Set false to
    require manual ``ops/h200-spark-reenable-aliases.sh``."""


class PrivacySettings(_Frozen):
    require_readonly_rootfs: bool = True
    require_swap_disabled: bool = True
    require_hibernation_masked: bool = True
    require_coredumps_disabled: bool = True
    allowed_writable_paths: tuple[Path, ...] = (Path("/tmp"),)  # noqa: S108 — tmpfs, asserted
    """The complete set of paths the process may write. Audited at startup and on every
    readiness probe, because a mount can change under a running process."""

    log_retention_hours: PositiveInt = 6
    """Server logs are operational metadata with a short life, not a record of use."""


class ObservabilitySettings(_Frozen):
    log_level: LogLevel = LogLevel.INFO
    log_format: LogFormat = LogFormat.JSON
    metrics_enabled: bool = True
    decision_log_enabled: bool = True
    """Not optional in any profile: an admission decision without a record is a bug."""

    probe_timeout_ms: PositiveInt = 1_000
    """How long a single component's health probe may take before it counts as failing.

    Short on purpose. The probe contract says cheap and non-blocking, so exceeding a
    second means the component is wedged — which is exactly what the probe exists to
    report, and reporting it late is the same as not reporting it."""


class SecuritySettings(_Frozen):
    identity_mode: IdentityMode
    admin_enabled: bool = True
    admin_requires_auth: bool = True
    client_ca_file: Path | None = None
    token_file: Path | None = None
    """A path read once at boot. Secrets never appear in a TOML file or a log record."""

    @model_validator(mode="after")
    def _mode_has_its_material(self) -> SecuritySettings:
        if self.identity_mode.is_mutual_tls and self.client_ca_file is None:
            raise ValueError("identity_mode=mutual_tls requires client_ca_file")
        if self.identity_mode is IdentityMode.TOKEN and self.token_file is None:
            raise ValueError("identity_mode=token requires token_file")
        return self


class EngineMode(StrEnum):
    LOCAL = "local"
    """No engine process. ``InMemoryBudgetManager`` + the null runner — Phase 1 behaviour.

    Still the default, and that is a deliberate statement rather than an oversight: a profile
    that has not been told where its engine is has no business starting one. But it does mean
    **the GPU path is off until a profile sets `mode = "remote"`**, and no shipped profile did,
    which is why nothing had ever exercised the supervisor outside its unit tests."""

    REMOTE = "remote"
    """The engine runs as its own process, reached over the UDS. See :class:`EngineLaunch` for
    *who starts it* — a separate question, and conflating the two is what left the compose
    topology unable to boot."""


class EngineLaunch(StrEnum):
    """Who owns the engine process. Orthogonal to :class:`EngineMode`.

    The design's §15.4 asserted both halves of a contradiction — that the supervisor "spawns it,
    watches it, and restarts it" *and* that "in compose terms both containers exist". Those
    cannot both hold: ``asyncio.create_subprocess_exec`` starts a child in the caller's own
    container, so a peer container is not something the supervisor can spawn. Making the choice
    explicit is the fix; defaulting to SPAWN preserves existing behaviour.
    """

    SPAWN = "spawn"
    """The supervisor starts the engine as a child and owns its lifecycle: watch, SIGTERM,
    restart. Correct when both processes share a container."""

    ATTACH = "attach"
    """The engine is already running and the supervisor connects to it. Correct for the
    two-container compose topology, where the orchestrator owns restart because a container
    cannot be a subprocess of another container.

    The address is then **agreed configuration** rather than something the supervisor assigns,
    which is what was missing: ``spark_engine`` requires ``SPARK_ENGINE_ADDRESS`` and refuses to
    guess, so the engine container exited at boot with ``SPARK_ENGINE_ADDRESS is not set`` while
    the API container spawned a second, GPU-less engine of its own."""


class EngineSettings(_Frozen):
    mode: EngineMode = EngineMode.LOCAL
    launch: EngineLaunch = EngineLaunch.SPAWN

    uds_path: str = "/tmp/spark-engine.sock"  # noqa: S108 — tmpfs, and asserted so by the compose contract
    """Where the engine binds and the API connects.

    Under ATTACH this must resolve to the **same shared tmpfs in both containers**. The default
    is per-container ``/tmp``, which is private, so a two-container deployment has to point this
    at the shared mount (compose uses ``/var/run/spark/engine.sock``) or the two processes each
    hold their own socket in their own filesystem and never meet."""

    executable: str = Field(default_factory=lambda: f"{sys.executable} -m spark_engine")
    """The argv used under SPAWN, space-separated.

    Derived from the running interpreter rather than written down. The previous literal was
    ``.venv/Scripts/python.exe -m spark_engine`` — a Windows developer path, hardcoded as the
    default for every platform, which could not have spawned on any Linux host this runs on (the
    H200, the DGX Spark, or inside either image). ``sys.executable`` is correct in a venv, in a
    container, and on all three operating systems."""


class Settings(BaseSettings):
    """The root. Built by ``config.loader``; received by everything else as a slice."""

    environment: Environment
    server: ServerSettings
    memory: MemorySettings
    scheduler: SchedulerSettings
    models: ModelSettings
    privacy: PrivacySettings
    observability: ObservabilitySettings
    security: SecuritySettings
    engine: EngineSettings = Field(default_factory=EngineSettings)

    model_config = SettingsConfigDict(
        env_prefix="SPARK_",
        env_nested_delimiter="__",
        extra="forbid",
        frozen=True,
    )
