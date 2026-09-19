"""The composition root — the single place where concrete classes are instantiated.

Constructs the object graph in dependency order, wires health providers and metrics,
binds dependencies into the ASGI app, and returns a ``SparkRuntime`` handle.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI

from spark.bootstrap.supervisor import EngineSupervisor
from spark.bootstrap.wiring import assert_wiring
from spark.common.clock import Clock, SystemClock
from spark.common.context import Deadline, WorkloadClass
from spark.common.errors import EngineCrashError
from spark.common.ids import ComponentId, ModelAlias, ModelDigest, TenantId
from spark.common.result import Err
from spark.common.units import Bytes, Millis, Tokens
from spark.config.settings import (
    EngineLaunch,
    EngineMode,
    IdentityMode,
    PluginSourceKind,
    Settings,
)
from spark.gateway.app import SparkDependencies, create_app
from spark.gateway.middleware.identity import (
    FakeIdentityProvider,
    IdentityProvider,
    MutualTlsIdentityProvider,
    TokenIdentityProvider,
)
from spark.health.registry import HealthRegistry
from spark.hostguard.assertions import HostPolicy
from spark.hostguard.auditor import ZeroPersistenceAuditor
from spark.hostguard.host import LinuxHost
from spark.interfaces.engine import EngineState, Frame
from spark.interfaces.lifecycle import Component
from spark.interfaces.memory import KVSpec
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.model_manager import AliasTable, ModelRegistry
from spark.interfaces.plugin import PluginSource
from spark.interfaces.runner import ABI_VERSION, DeclaredCapabilities, RunnerDescription
from spark.interfaces.scheduler import Cost, DispatchBudget
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.memory.kv_cost import TwoTermKVCostModel
from spark.memory.remote import RemoteBudgetClient
from spark.memory.snapshot import MemorySnapshot
from spark.models.aliases import InMemoryAliasTable
from spark.models.manager import ManagerPolicy, ModelManager, RunnerFactory
from spark.models.registry import FilesystemPluginSource, PluginRegistry
from spark.models.residency import ResidencyMachine
from spark.models.signing import AcceptUnsigned, RefuseUnsigned
from spark.models.sources import OciPluginSource
from spark.observability.decisions import StructlogDecisionLog
from spark.observability.logging import get_logger
from spark.observability.metrics import NullMetricsSink, PrometheusMetricsSink
from spark.observability.status_report import StatusSources, build_status_report
from spark.plugins.adapters.null import NullProfile, NullRunnerFactory
from spark.plugins.adapters.remote import RemoteRunnerFactory
from spark.scheduler.admission import AdmissionController
from spark.scheduler.dispatch import CompletionRegistry
from spark.scheduler.dispatch_registry import default_registry
from spark.scheduler.fairness import TokenBucketFairness
from spark.scheduler.loop import SchedulerLoop
from spark.scheduler.queues import BoundedQueuePolicy
from spark.scheduler.router import CapabilityRouter


@dataclass(frozen=True, slots=True)
class SparkRuntime:
    """Handle to the assembled runtime, its components and its ASGI app."""

    settings: Settings
    clock: Clock
    metrics: MetricsSink
    health_registry: HealthRegistry
    app: FastAPI
    components: tuple[Component, ...]


class _RegistryKVSpecs:
    """A ``KVSpecSource`` over the alias table and the plugin registry.

    The concrete answer to a question admission is not allowed to ask directly: the
    scheduler may not import ``models``, so it receives this and never learns that a
    manifest exists. Resolution is alias → digest → manifest, and any break in that
    chain returns ``None``, which admission turns into ``no_route``.

    Returning ``None`` rather than raising is deliberate. An alias pointing at nothing
    is the normal state of a runtime whose registry is empty, and normal states should
    not travel as exceptions.
    """

    def __init__(self, aliases: AliasTable, registry: ModelRegistry[KVSpec]) -> None:
        self._aliases = aliases
        self._registry = registry

    async def kv_spec(self, alias: ModelAlias) -> KVSpec | None:
        resolved = await self._aliases.resolve(alias)
        if isinstance(resolved, Err):
            return None
        manifest = await self._registry.manifest(resolved.value)
        if isinstance(manifest, Err):
            return None
        # ModelManifest satisfies KVSpec structurally — it exposes both terms as
        # properties — which is why interfaces never has to learn the concrete type.
        return manifest.value


def _load_tokens(token_file: str | None) -> dict[str, TenantId]:
    """Read a simple token:tenant mapping file."""
    if token_file is None:
        return {}

    path = Path(token_file)
    if not path.is_file():
        return {}
    tokens: dict[str, TenantId] = {}
    for raw_line in path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(":", 1)
        if len(parts) == 2:  # noqa: PLR2004
            token, tenant = parts[0].strip(), parts[1].strip()
            tokens[token] = TenantId(tenant)
    return tokens


class _EngineLifecycleAdapter:
    def __init__(
        self,
        supervisor: EngineSupervisor,
        clock: Clock,
        spawn_timeout: Millis,
        configured_total: int,
    ) -> None:
        self._supervisor = supervisor
        self._clock = clock
        self._spawn_timeout = spawn_timeout
        self._configured_total = configured_total
        self._on_lost: Callable[[], Awaitable[None]] | Callable[[], None] | None = None
        self._on_recovered: Callable[[], Awaitable[None]] | None = None
        self._watch_task: asyncio.Task[None] | None = None
        self._running = False

    def set_on_lost(
        self, on_lost: Callable[[], Awaitable[None]] | Callable[[], None]
    ) -> None:
        self._on_lost = on_lost

    def set_on_recovered(self, on_recovered: Callable[[], Awaitable[None]] | None) -> None:
        self._on_recovered = on_recovered

    @property
    def component_id(self) -> ComponentId:
        return self._supervisor.component_id

    @property
    def engine_state(self) -> EngineState:
        """The supervisor's state, for admission's fail-closed gate.

        Named ``engine_state`` rather than ``state`` because this adapter is a ``Component``
        and ``state`` on a lifecycle object reads as the adapter's own.
        """
        return self._supervisor.state

    async def start(self) -> None:
        deadline = Deadline.after(self._clock, self._spawn_timeout)
        report = await self._supervisor.start(deadline)
        self._supervisor.reconcile(report, self._configured_total)
        self._running = True
        self._watch_task = asyncio.create_task(self._watch_loop())

    async def _watch_loop(self) -> None:
        while self._running:
            if self._supervisor.state is EngineState.LOST:
                if self._on_lost is not None:
                    result = self._on_lost()
                    if inspect.isawaitable(result):
                        await result
                try:
                    deadline = Deadline.after(self._clock, self._spawn_timeout)
                    report = await self._supervisor.restart(deadline)
                    self._supervisor.reconcile(report, self._configured_total)
                    if self._on_recovered is not None:
                        await self._on_recovered()
                except Exception as exc:
                    get_logger("engine.adapter").error("engine_restart_failed", error=str(exc))
            await self._clock.sleep(Millis(100))

    async def stop(self, deadline: Deadline) -> None:
        self._running = False
        if self._watch_task is not None:
            self._watch_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._watch_task
        await self._supervisor.stop(deadline)


class _ChannelProxy:
    def __init__(self, supervisor: EngineSupervisor) -> None:
        self._supervisor = supervisor

    async def call(self, frame: Frame, deadline: Deadline) -> Frame:
        return await self._supervisor.channel.call(frame, deadline)

    async def stream(self, frame: Frame, deadline: Deadline) -> AsyncIterator[Frame]:
        async for f in self._supervisor.channel.stream(frame, deadline):
            yield f

    async def cancel(self, correlation: str) -> None:
        await self._supervisor.channel.cancel(correlation)


def build_runtime(settings: Settings) -> SparkRuntime:  # noqa: PLR0915 — the composition root; its length is the object graph
    """Build the runtime object graph according to settings.

    Only ``bootstrap`` assembles the graph. Interfaces and domain logic
    receive dependencies constructor-injected.
    """
    clock: Clock = SystemClock()

    # --- 0. Observability ---
    metrics: MetricsSink = (
        PrometheusMetricsSink() if settings.observability.metrics_enabled else NullMetricsSink()
    )

    health_registry = HealthRegistry(
        clock, metrics, probe_timeout_ms=Millis(settings.observability.probe_timeout_ms)
    )

    # --- 1. Hostguard ---
    host_inspector = LinuxHost()
    host_policy = HostPolicy(
        require_readonly_rootfs=settings.privacy.require_readonly_rootfs,
        require_swap_disabled=settings.privacy.require_swap_disabled,
        require_hibernation_masked=settings.privacy.require_hibernation_masked,
        require_coredumps_disabled=settings.privacy.require_coredumps_disabled,
        allowed_writable_paths=settings.privacy.allowed_writable_paths,
    )
    host_auditor = ZeroPersistenceAuditor(
        host=host_inspector, policy=host_policy, clock=clock, metrics=metrics
    )
    health_registry.register(host_auditor)

    # --- 2. Memory ---
    budget_policy = BudgetPolicy(
        total_device_bytes=Bytes(settings.memory.total_device_bytes),
        reserve_bytes=Bytes(settings.memory.reserve_bytes),
        kv_pool_bytes=Bytes(settings.memory.kv_pool_bytes),
        weights_pool_bytes=(
            Bytes(settings.memory.weights_pool_bytes)
            if settings.memory.weights_pool_bytes is not None
            else None
        ),
        activation_pool_bytes=(
            Bytes(settings.memory.activation_pool_bytes)
            if settings.memory.activation_pool_bytes is not None
            else None
        ),
        external_reserved_bytes=Bytes(settings.memory.external_reserved_bytes),
        physical_hbm_bytes=(
            Bytes(settings.memory.physical_hbm_bytes)
            if settings.memory.physical_hbm_bytes is not None
            else None
        ),
        lease_ttl=Millis(settings.memory.lease_ttl_ms),
        max_leases=settings.memory.max_leases,
        overrun_tolerance_pct=settings.memory.overrun_tolerance_pct,
        max_tenant_share_pct=settings.memory.max_tenant_share_pct,
    )
    memory_manager: InMemoryBudgetManager | RemoteBudgetClient
    runner_factory: RunnerFactory

    _kv_cost_model = TwoTermKVCostModel()

    # Optional remote components
    engine_adapter: _EngineLifecycleAdapter | None = None

    if settings.engine.mode == EngineMode.REMOTE:
        supervisor = EngineSupervisor(
            address=settings.engine.uds_path,
            clock=clock,
            metrics=metrics,
            argv=tuple(settings.engine.executable.split(" ")),
            spawns=settings.engine.launch is EngineLaunch.SPAWN,
        )
        engine_adapter = _EngineLifecycleAdapter(
            supervisor=supervisor,
            clock=clock,
            spawn_timeout=Millis(120_000),  # Matches default SupervisorPolicy
            configured_total=settings.memory.total_device_bytes,
        )

        channel_proxy = _ChannelProxy(supervisor)

        memory_manager = RemoteBudgetClient(
            channel=channel_proxy, clock=clock, logger=get_logger("memory.remote")
        )
        runner_factory = RemoteRunnerFactory(
            resolve=lambda _digest: None,
            channel=channel_proxy,
            clock=clock,
        )
    else:
        memory_manager = InMemoryBudgetManager(budget_policy, clock, metrics)
        # resolve is bound after PluginRegistry exists (see below). A boot-time empty map
        # would never see digests discovered at scan; returning None here is the old bug
        # that made every LOCAL enable fail with "no null-runner profile".
        runner_factory = NullRunnerFactory(
            resolve=lambda _digest: None,
            clock=clock,
            cost=_kv_cost_model,
        )

    health_registry.register(memory_manager)

    # --- 3. Decisions ---
    decision_sink = StructlogDecisionLog(metrics)

    # --- 4. Scheduler ---
    fairness = TokenBucketFairness(
        capacity=Cost(settings.scheduler.fairness.bucket_capacity),
        refill_per_second=Cost(settings.scheduler.fairness.refill_per_second),
        clock=clock,
    )

    queue_depths: dict[WorkloadClass, int] = {
        wc: settings.scheduler.queue_depth[wc] for wc in WorkloadClass
    }
    queues = BoundedQueuePolicy(depths=queue_depths, clock=clock)

    # --- 5. Models & Plugins ---
    # Phase 1 §Q3 predicted this milestone as "a class and one line of `bootstrap/container.py`".
    # It was a class and *this* line — plus one settings field, because the choice of source is
    # a per-deployment decision and the composition root must be told, not infer. That is the
    # abstraction holding: no other line in this file changed, and neither did the registry,
    # the validator, the manifest schema or the ABI.
    plugin_source: PluginSource = (
        OciPluginSource(settings.models.registry_root)
        if settings.models.source_kind is PluginSourceKind.OCI
        else FilesystemPluginSource(settings.models.registry_root)
    )
    verifier = (
        AcceptUnsigned(i_accept_unsigned_models=True)
        if not settings.models.require_signatures
        else RefuseUnsigned()
    )
    plugin_registry = PluginRegistry(
        source=plugin_source,
        verifier=verifier,
        metrics=metrics,
        require_signatures=settings.models.require_signatures,
    )

    if isinstance(runner_factory, NullRunnerFactory):
        def _null_profile_for(digest: ModelDigest) -> NullProfile | None:
            """Assemble NullProfile from the scanned manifest (NullProfile contract)."""
            entry = plugin_registry.entry(digest)
            if entry is None:
                return None
            manifest = entry.manifest
            return NullProfile(
                description=RunnerDescription(
                    abi_version=ABI_VERSION,
                    digest=digest,
                    runner_kind=manifest.runtime.runner.value,
                    modalities=frozenset(manifest.capabilities.modalities),
                    max_context_tokens=manifest.max_context_tokens,
                    supports_streaming=manifest.streams,
                    supports_cancellation=True,
                ),
                weight_bytes=manifest.weight_bytes,
                kv_spec=manifest,
                kv_capacity=Bytes(settings.memory.kv_pool_bytes),
            )

        runner_factory._resolve = _null_profile_for

    alias_table = InMemoryAliasTable(metrics)
    residency = ResidencyMachine(clock, metrics)

    model_manager = ModelManager(
        registry=plugin_registry,
        aliases=alias_table,
        residency=residency,
        memory=memory_manager,
        runners=runner_factory,
        clock=clock,
        metrics=metrics,
        policy=ManagerPolicy(
            kv_pool_bytes=Bytes(settings.memory.kv_pool_bytes),
            max_llm_residents=settings.models.max_llm_residents,
            max_non_llm_residents=settings.models.max_non_llm_residents,
            eviction_tick_ms=Millis(settings.models.eviction_tick_ms),
            eviction_enabled=settings.models.eviction_enabled,
            # Always on in deployment: WEIGHTS leases must outlive weights_lease_ttl while
            # models stay READY (multidomain stress saw weights_committed_bytes=0 otherwise).
            weights_lease_renewal_enabled=True,
            autoload_aliases=tuple(str(a) for a in settings.models.autoload_aliases),
            reload_on_engine_recover=settings.models.reload_on_engine_recover,
        ),
    )
    health_registry.register(model_manager)

    def _get_capabilities(digest: ModelDigest) -> DeclaredCapabilities | None:
        entry = plugin_registry.entry(digest)
        # `declares()`, not `.capabilities`: the matcher consumes frozensets, and the
        # raw section is tuples. Passing the section made every match a type error
        # waiting for the first request that actually declared a requirement.
        return entry.manifest.declares() if entry is not None else None

    router = CapabilityRouter(
        aliases=alias_table,
        get_runner=model_manager.handle_for,
        get_capabilities=_get_capabilities,
    )

    def _get_engine_state() -> EngineState:
        if settings.engine.mode == EngineMode.REMOTE and engine_adapter:
            return engine_adapter.engine_state
        return EngineState.SERVING  # Always serving for local mode

    admission = AdmissionController(
        fairness=fairness,
        memory=memory_manager,
        queues=queues,
        decisions=decision_sink,
        metrics=metrics,
        clock=clock,
        timeout_ms=Millis(settings.scheduler.admission_timeout_ms),
        cost_model=_kv_cost_model,
        kv_specs=_RegistryKVSpecs(alias_table, plugin_registry),
        get_engine_state=_get_engine_state,
    )

    completions = CompletionRegistry()

    budget = DispatchBudget(
        max_requests=settings.scheduler.max_requests_per_tick,
        max_prefill_tokens=Tokens(settings.scheduler.max_prefill_tokens_per_tick),
        max_cost=Cost(settings.scheduler.max_cost_per_tick),
    )

    scheduler_loop = SchedulerLoop(
        queues=queues,
        router=router,
        memory=memory_manager,
        completions=completions,
        clock=clock,
        metrics=metrics,
        tick_interval_ms=Millis(settings.scheduler.tick_interval_ms),
        budget=budget,
        dispatchers=default_registry(),
        inflight=model_manager.inflight,
    )

    # --- 6. Security & Identity ---
    identity_provider: IdentityProvider
    if settings.security.identity_mode is IdentityMode.FAKE:
        identity_provider = FakeIdentityProvider()
    elif settings.security.identity_mode is IdentityMode.TOKEN:
        token_path = str(settings.security.token_file) if settings.security.token_file else None
        tokens = _load_tokens(token_path)
        identity_provider = TokenIdentityProvider(tokens)
    else:
        # mTLS ships in S3-M5. Before it, this branch constructed a provider that raised at
        # boot, so the production profile exited 78 and had done since Phase 1 — documented in
        # docker-compose.yml as "the design working, not a defect", which it was, for two phases.
        ca_file = settings.security.client_ca_file
        assert ca_file is not None  # noqa: S101 — SecuritySettings refuses mutual_tls without it
        identity_provider = MutualTlsIdentityProvider(ca_file)

    # --- 7. Gateway Dependencies & Application ---
    def _memory_snapshot() -> MemorySnapshot | None:
        snap_fn = getattr(memory_manager, "snapshot", None)
        if snap_fn is None:
            return None
        try:
            return snap_fn()
        except Exception:  # noqa: BLE001 — status must not raise
            return None

    async def _status_refresh() -> None:
        """Pull remote engine ledger into the sync snapshot cache before status build."""
        refresh = getattr(memory_manager, "refresh_snapshot", None)
        if not callable(refresh):
            return
        try:
            await refresh()
        except Exception:  # noqa: BLE001 — status must not raise
            return

    def _queue_depths() -> dict[str, int]:
        depths_fn = getattr(queues, "depths", None)
        if depths_fn is None:
            return {}
        return dict(depths_fn())

    def _list_aliases() -> tuple[ModelAlias, ...]:
        return alias_table.aliases()

    def _alias_digest(alias: ModelAlias) -> str | None:
        binding = alias_table.binding(alias)
        return str(binding.digest) if binding is not None else None

    def _alias_chat_template(alias: ModelAlias) -> dict[str, object] | None:
        """The framing declared by the model currently bound to *alias*.

        Sync on purpose: status must not await, and the registry keeps the parsed manifest
        on the entry. Fail-soft everywhere — an unbound alias, an evicted digest or a model
        with no chat feature all publish None, which the consumer reads as "I cannot render
        for this role" rather than as a licence to guess.
        """
        binding = alias_table.binding(alias)
        if binding is None:
            return None
        entry = plugin_registry.entry(binding.digest)
        if entry is None:
            return None
        template = entry.manifest.capabilities.chat_template
        if template is None:
            return None
        return template.model_dump(mode="json", exclude_none=True)

    def _resource_config() -> dict[str, object]:
        return {
            "physical_hbm_bytes": settings.memory.physical_hbm_bytes,
            "spark_managed_capacity_bytes": settings.memory.total_device_bytes,
            "external_reserved_capacity_bytes": settings.memory.external_reserved_bytes,
            "safety_reserve_bytes": settings.memory.reserve_bytes,
        }

    status_sources = StatusSources(
        engine_state=_get_engine_state,
        memory_snapshot=_memory_snapshot,
        queue_depths=_queue_depths,
        pending_completions=completions.pending_count,
        list_aliases=_list_aliases,
        alias_digest=_alias_digest,
        residency_records=model_manager.records,
        request_path_residency=settings.models.request_path_residency,
        resource_config=_resource_config,
        residency_views=model_manager.residency_resource_views,
        alias_chat_template=_alias_chat_template,
    )

    deps = SparkDependencies(
        admission=admission,
        health_registry=health_registry,
        metrics_sink=metrics,
        identity_provider=identity_provider,
        clock=clock,
        completions=completions,
        model_manager_handle=model_manager,
        engine_state=_get_engine_state,
        status_builder=lambda: build_status_report(status_sources),
        request_path_residency=settings.models.request_path_residency,
        admin_enabled=settings.security.admin_enabled,
        admin_requires_auth=settings.security.admin_requires_auth,
        max_body_bytes=settings.server.max_body_bytes,
        max_inflight=settings.server.max_inflight_requests,
        request_timeout_ms=settings.server.request_timeout_ms,
        status_refresh=_status_refresh,
    )

    app = create_app(deps)

    base_components: tuple[Component, ...] = (
        host_auditor,
        memory_manager,
        model_manager,
        admission,
        scheduler_loop,
    )

    # Engine supervisor MUST start before the IPC client, and stop after it.
    remote_components: list[Component] = []
    if engine_adapter is not None:

        async def on_engine_lost() -> None:
            # Snapshot + reset residency before clearing the filesystem catalog so recover
            # knows which digests to reload after re-scan.
            clear_snap = getattr(memory_manager, "clear_snapshot", None)
            if callable(clear_snap):
                clear_snap()
            await model_manager.note_engine_lost()
            plugin_registry.clear()
            completions.fail_all(EngineCrashError("engine crashed or restarted"))

        async def on_engine_recovered() -> None:
            await model_manager.recover_residents()

        engine_adapter.set_on_lost(on_engine_lost)
        engine_adapter.set_on_recovered(on_engine_recovered)
        remote_components.append(engine_adapter)

    components = tuple(remote_components) + base_components

    runtime = SparkRuntime(
        settings=settings,
        clock=clock,
        metrics=metrics,
        health_registry=health_registry,
        app=app,
        components=components,
    )

    assert_wiring(runtime)
    return runtime
