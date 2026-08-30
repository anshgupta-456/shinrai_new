"""C1–C6 global H200 resource management: pressure eviction, budget, status."""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.common.clock import FakeClock
from spark.common.ids import ModelAlias, ModelDigest
from spark.common.result import Err, Ok, unwrap
from spark.common.units import Bytes, Millis, Nanos, gib
from spark.interfaces.engine import EngineState
from spark.interfaces.memory import PoolId
from spark.interfaces.model_manager import EnableFailure, ResidencyState
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.models.aliases import InMemoryAliasTable
from spark.models.manager import PROCESS_FLOOR_BYTES, ManagerPolicy, ModelManager
from spark.models.manifest import ResidencyTier
from spark.models.registry import FilesystemPluginSource, PluginRegistry, compute_digest
from spark.models.residency import ResidencyMachine
from spark.models.residency_policy import EvictionCandidate, ResidencyPolicy
from spark.observability.metrics import NullMetricsSink
from spark.observability.status_report import StatusSources, build_status_report
from tests.fixtures import manifests, runners
from tests.fixtures.signing import Signer

FLOOR = PROCESS_FLOOR_BYTES
SMALL_WEIGHT = 1_000_000


def _aux_manifest(
    *,
    name: str,
    weight: int = SMALL_WEIGHT,
    tier: str = "warm",
    idle: int = 600,
    eviction_priority: int = 100,
    minimum_residency: bool = False,
) -> bytes:
    doc = manifests.document()
    doc["metadata"] = {
        "name": name,
        "version": "2026.08.08",
        "license": "mit",
        "producer": "test",
    }
    doc["runtime"] = {
        "runner": "null",
        "runner_image": "registry.test/null:1",
        "min_abi": 1,
        "arch": ["amd64"],
        "compute": ["sm_90"],
    }
    doc["capabilities"] = {
        "modalities": ["text", "vision"],
        "features": ["chat", "streaming"],
        "languages": ["en"],
        "max_context": 1024,
        "supports_chunked_prefill": True,
        # Declaring chat obliges a framing. The strings are arbitrary here — this
        # fixture exercises budget and eviction, not prompting — but a manifest that
        # claims chat without a template is exactly what the schema now refuses.
        "chat_template": {
            "system_role": "native",
            "system": {"prefix": "<s>", "suffix": "</s>"},
            "user": {"prefix": "<u>", "suffix": "</u>"},
            "assistant": {"prefix": "<a>", "suffix": "</a>"},
            "generation_prefix": "<a>",
            "stop": ["</a>"],
        },
    }
    doc["resources"] = {
        "quantization": "q4_0",
        "weight_bytes": weight,
        "kv_bytes_per_token": 64,
        "kv_seq_const_bytes": 1024,
        "attention": "full",
        "cost_model": "batch_working_set",
        "activation_high_water_bytes": 1024,
    }
    doc["policy"] = {
        "tier": tier,
        "residency_class": "auxiliary",
        "idle_timeout_s": idle,
        "eviction_priority": eviction_priority,
        "load_priority": 50,
        "minimum_residency": minimum_residency,
        "max_concurrent_sequences": 1,
        "max_context_per_session": 1024,
        "forbidden_flags": [],
    }
    doc["health"] = {
        "readiness_probe": "generate_one_token",
        "warmup_prompts": 0,
        "slo_p95_first_token_ms": 100,
    }
    doc["privacy"] = {"stateless": True}
    return manifests.serialise(doc)


async def _stage_pair(
    tmp_path: Path,
    *,
    weights_pool: Bytes,
    total: Bytes | None = None,
    policy: ManagerPolicy | None = None,
    a_kwargs: dict | None = None,
    b_kwargs: dict | None = None,
) -> tuple[
    ModelManager,
    InMemoryBudgetManager,
    InMemoryAliasTable,
    ModelDigest,
    ModelDigest,
    FakeClock,
]:
    signer = Signer.generate()
    raw_a = _aux_manifest(name="model-a", **(a_kwargs or {}))
    raw_b = _aux_manifest(name="model-b", **(b_kwargs or {}))
    for name, raw in (("model-a", raw_a), ("model-b", raw_b)):
        d = tmp_path / name
        d.mkdir()
        (d / "model.yaml").write_bytes(raw)
        (d / "model.yaml.minisig").write_bytes(signer.sign(raw))
        (d / "weights.gguf").write_bytes(b"")

    dig_a = compute_digest(raw_a)
    dig_b = compute_digest(raw_b)
    clock = FakeClock()
    metrics = NullMetricsSink()
    registry = PluginRegistry(
        FilesystemPluginSource(tmp_path),
        signer.verifier(),
        metrics,
        require_signatures=True,
    )
    device = total if total is not None else Bytes(int(weights_pool) + int(gib(2)))
    memory = InMemoryBudgetManager(
        BudgetPolicy(
            total_device_bytes=device,
            reserve_bytes=gib(1),
            kv_pool_bytes=Bytes(64 * 1024 * 1024),
            weights_pool_bytes=weights_pool,
            lease_ttl=Millis(300_000),
            max_leases=8,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=100.0,
        ),
        clock,
        metrics,
    )
    aliases = InMemoryAliasTable(metrics)
    runners_by = {
        dig_a: runners.honest(dig_a, Bytes(SMALL_WEIGHT)),
        dig_b: runners.honest(dig_b, Bytes(SMALL_WEIGHT)),
    }

    async def factory(digest: ModelDigest):
        return runners_by[digest]

    manager = ModelManager(
        registry,
        aliases,
        ResidencyMachine(clock, metrics),
        memory,
        factory,
        clock,
        metrics,
        policy=policy if policy is not None else ManagerPolicy(max_non_llm_residents=4),
    )
    await manager.start()
    return manager, memory, aliases, dig_a, dig_b, clock


def test_pick_pressure_victims_skips_pinned_and_inflight() -> None:
    pinned = EvictionCandidate(
        digest=ModelDigest("sha256:" + "a" * 64),
        tier=ResidencyTier.PINNED,
        state=ResidencyState.READY,
        weight_bytes=Bytes(FLOOR),
        inflight_count=0,
        idle_duration_ns=Nanos(10**12),
        eviction_priority=0,
        minimum_residency=False,
    )
    busy = EvictionCandidate(
        digest=ModelDigest("sha256:" + "b" * 64),
        tier=ResidencyTier.WARM,
        state=ResidencyState.READY,
        weight_bytes=Bytes(FLOOR),
        inflight_count=1,
        idle_duration_ns=Nanos(10**12),
        eviction_priority=0,
        minimum_residency=False,
    )
    idle = EvictionCandidate(
        digest=ModelDigest("sha256:" + "c" * 64),
        tier=ResidencyTier.WARM,
        state=ResidencyState.READY,
        weight_bytes=Bytes(FLOOR),
        inflight_count=0,
        idle_duration_ns=Nanos(10**12),
        eviction_priority=10,
        minimum_residency=False,
    )
    chosen = ResidencyPolicy.pick_pressure_victims(
        (pinned, busy, idle), needed_bytes=Bytes(FLOOR)
    )
    assert chosen == (idle.digest,)


def test_external_reserved_reduces_allocatable() -> None:
    policy = BudgetPolicy(
        total_device_bytes=gib(10),
        reserve_bytes=gib(1),
        kv_pool_bytes=gib(2),
        weights_pool_bytes=gib(2),
        activation_pool_bytes=gib(1),
        external_reserved_bytes=gib(2),
        lease_ttl=Millis(1000),
        max_leases=8,
        overrun_tolerance_pct=5.0,
        max_tenant_share_pct=100.0,
    )
    assert int(policy.allocatable) == int(gib(10)) - int(gib(1)) - int(gib(2))


def test_status_report_tags_physical_hbm_unavailable() -> None:
    report = build_status_report(
        StatusSources(
            engine_state=lambda: EngineState.SERVING,
            memory_snapshot=lambda: None,
            queue_depths=lambda: {},
            pending_completions=lambda: 0,
            list_aliases=lambda: (),
            alias_digest=lambda _a: None,
            residency_records=lambda: (),
            request_path_residency=True,
            resource_config=lambda: {
                "physical_hbm_bytes": None,
                "spark_managed_capacity_bytes": 112_000_000_000,
                "external_reserved_capacity_bytes": 0,
                "safety_reserve_bytes": 6_000_000_000,
            },
        )
    )
    assert report["resources"]["physical_hbm_bytes"]["provenance"] == "UNAVAILABLE"
    assert report["resources"]["hardware_utilization"]["provenance"] == "UNAVAILABLE"
    assert report["resources"]["spark_managed_capacity_bytes"]["value"] == 112_000_000_000


@pytest.mark.asyncio
async def test_pressure_eviction_frees_weight_budget(tmp_path: Path) -> None:
    one_slot = Bytes(FLOOR + SMALL_WEIGHT + 1024)
    manager, memory, _aliases, dig_a, dig_b, _clock = await _stage_pair(
        tmp_path,
        weights_pool=one_slot,
        a_kwargs={"eviction_priority": 10},
        b_kwargs={"eviction_priority": 90},
    )
    assert isinstance(await manager.enable(dig_a), Ok)
    assert manager.state(dig_a) is ResidencyState.READY

    outcome = await manager.enable(dig_b)
    assert isinstance(outcome, Ok), getattr(outcome, "error", None)
    assert manager.state(dig_b) is ResidencyState.READY
    assert manager.state(dig_a) is ResidencyState.ABSENT
    # After reconcile the ledger charges measured weight bytes (runner-reported), not the
    # admission floor — one live WEIGHTS lease must remain for dig_b.
    weights = memory.snapshot().pools[PoolId.WEIGHTS]
    assert weights.leases == 1
    assert int(weights.outstanding) == SMALL_WEIGHT


@pytest.mark.asyncio
async def test_pinned_never_pressure_evicted(tmp_path: Path) -> None:
    one_slot = Bytes(FLOOR + SMALL_WEIGHT + 1024)
    manager, _memory, _aliases, dig_a, dig_b, _clock = await _stage_pair(
        tmp_path,
        weights_pool=one_slot,
        a_kwargs={"tier": "pinned", "idle": 0, "eviction_priority": 0},
        b_kwargs={"tier": "warm", "idle": 60},
    )
    assert isinstance(await manager.enable(dig_a), Ok)
    outcome = await manager.enable(dig_b)
    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.NO_MEMORY
    assert manager.state(dig_a) is ResidencyState.READY


@pytest.mark.asyncio
async def test_inflight_blocks_pressure_eviction(tmp_path: Path) -> None:
    one_slot = Bytes(FLOOR + SMALL_WEIGHT + 1024)
    manager, _memory, _aliases, dig_a, dig_b, _clock = await _stage_pair(
        tmp_path,
        weights_pool=one_slot,
        a_kwargs={"eviction_priority": 1},
        b_kwargs={"eviction_priority": 2},
    )
    assert isinstance(await manager.enable(dig_a), Ok)
    manager.inflight.enter(dig_a)
    outcome = await manager.enable(dig_b)
    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.NO_MEMORY
    assert manager.state(dig_a) is ResidencyState.READY
    manager.inflight.leave(dig_a)


@pytest.mark.asyncio
async def test_cold_alias_promotes_via_ensure_ready(tmp_path: Path) -> None:
    manager, _memory, aliases, dig_a, _dig_b, _clock = await _stage_pair(
        tmp_path,
        weights_pool=Bytes(2 * (FLOOR + SMALL_WEIGHT)),
        a_kwargs={"tier": "cold", "idle": 1},
        b_kwargs={"tier": "cold", "idle": 1},
    )
    alias = ModelAlias("factory-vlm")
    unwrap(await aliases.flip(alias, dig_a, fence=aliases.fence(alias)))
    assert manager.state(dig_a) is ResidencyState.ABSENT
    handle = unwrap(await manager.ensure_ready(alias))
    assert handle.digest == dig_a
    assert manager.state(dig_a) is ResidencyState.READY


@pytest.mark.asyncio
async def test_unknown_alias_fails_closed(tmp_path: Path) -> None:
    manager, *_rest = await _stage_pair(
        tmp_path, weights_pool=Bytes(2 * (FLOOR + SMALL_WEIGHT))
    )
    outcome = await manager.ensure_ready(ModelAlias("not-a-real-alias"))
    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.UNKNOWN_DIGEST
    assert outcome.error.code == "unknown_alias"


@pytest.mark.asyncio
async def test_insufficient_budget_rejects_when_no_victims(tmp_path: Path) -> None:
    tiny = Bytes(FLOOR + SMALL_WEIGHT + 1024)
    manager, _memory, _aliases, dig_a, dig_b, _clock = await _stage_pair(
        tmp_path,
        weights_pool=tiny,
        a_kwargs={"minimum_residency": True, "eviction_priority": 0},
        b_kwargs={},
    )
    assert isinstance(await manager.enable(dig_a), Ok)
    outcome = await manager.enable(dig_b)
    assert isinstance(outcome, Err)
    assert outcome.error.failure is EnableFailure.NO_MEMORY
