"""The composition root — the single place where concrete classes are instantiated.

Constructs the object graph in dependency order, wires health providers and metrics,
binds dependencies into the ASGI app, and returns a ``SparkRuntime`` handle.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI

from spark.bootstrap.wiring import assert_wiring
from spark.common.clock import Clock, SystemClock
from spark.common.context import WorkloadClass
from spark.common.ids import ModelAlias, TenantId
from spark.common.result import Err
from spark.common.units import Bytes, Millis, Tokens
from spark.config.settings import IdentityMode, Settings
from spark.gateway.app import SparkDependencies, create_app
from spark.gateway.middleware.identity import (
    FailClosedIdentityProvider,
    FakeIdentityProvider,
    IdentityProvider,
    TokenIdentityProvider,
)
from spark.health.registry import HealthRegistry
from spark.hostguard.assertions import HostPolicy
from spark.hostguard.auditor import ZeroPersistenceAuditor
from spark.hostguard.host import LinuxHost
from spark.interfaces.lifecycle import Component
from spark.interfaces.memory import KVSpec
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.model_manager import AliasTable, ModelRegistry
from spark.interfaces.scheduler import Cost, DispatchBudget
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.memory.kv_cost import TwoTermKVCostModel
from spark.models.aliases import InMemoryAliasTable
from spark.models.manager import ModelManager
from spark.models.registry import FilesystemPluginSource, PluginRegistry
from spark.models.residency import ResidencyMachine
from spark.models.signing import AcceptUnsigned, RefuseUnsigned
from spark.observability.decisions import StructlogDecisionLog
from spark.observability.metrics import NullMetricsSink, PrometheusMetricsSink
from spark.plugins.adapters.null import NullRunnerFactory
from spark.scheduler.admission import AdmissionController
from spark.scheduler.dispatch import CompletionRegistry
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


def build_runtime(settings: Settings) -> SparkRuntime:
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
        lease_ttl=Millis(settings.memory.lease_ttl_ms),
        max_leases=settings.memory.max_leases,
        overrun_tolerance_pct=settings.memory.overrun_tolerance_pct,
        max_tenant_share_pct=settings.memory.max_tenant_share_pct,
    )
    memory_manager = InMemoryBudgetManager(budget_policy, clock, metrics)
    _kv_cost_model = TwoTermKVCostModel()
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
    plugin_source = FilesystemPluginSource(settings.models.registry_root)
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
    alias_table = InMemoryAliasTable(metrics)
    residency = ResidencyMachine(clock, metrics)
    runner_factory = NullRunnerFactory(
        resolve=lambda _digest: None,
        clock=clock,
        cost=_kv_cost_model,
    )
    model_manager = ModelManager(
        registry=plugin_registry,
        aliases=alias_table,
        residency=residency,
        memory=memory_manager,
        runners=runner_factory,
        clock=clock,
        metrics=metrics,
    )
    health_registry.register(model_manager)

    router = CapabilityRouter(
        aliases=alias_table,
        get_runner=lambda _digest: None,  # Phase 1: no resident models
    )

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
        identity_provider = FailClosedIdentityProvider()

    # --- 7. Gateway Dependencies & Application ---
    deps = SparkDependencies(
        admission=admission,
        health_registry=health_registry,
        metrics_sink=metrics,
        identity_provider=identity_provider,
        clock=clock,
        completions=completions,
        model_manager_handle=None,
        admin_enabled=settings.security.admin_enabled,
        admin_requires_auth=settings.security.admin_requires_auth,
        max_body_bytes=settings.server.max_body_bytes,
        max_inflight=settings.server.max_inflight_requests,
        request_timeout_ms=settings.server.request_timeout_ms,
    )

    app = create_app(deps)

    components: tuple[Component, ...] = (
        host_auditor,
        memory_manager,
        model_manager,
        admission,
        scheduler_loop,
    )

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
