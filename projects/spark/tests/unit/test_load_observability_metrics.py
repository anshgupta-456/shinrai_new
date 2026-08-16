"""S3-M12 O2 — load observability metrics after a successful enable."""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.common.clock import FakeClock
from spark.common.result import unwrap
from spark.common.units import Millis, gib
from spark.interfaces.runner import ModelRunner
from spark.memory.budget import BudgetPolicy, InMemoryBudgetManager
from spark.models.aliases import InMemoryAliasTable
from spark.models.manager import (
    KV_OCCUPANCY_AT_LOAD,
    LOAD_SECONDS,
    WEIGHT_BYTES,
    ManagerPolicy,
    ModelManager,
)
from spark.models.registry import FilesystemPluginSource, PluginRegistry, compute_digest
from spark.models.residency import ResidencyMachine
from spark.observability.metrics import (
    O2_KV_OCCUPANCY_AT_LOAD_SUFFIX,
    O2_LOAD_SECONDS_SUFFIX,
    O2_WEIGHT_BYTES_SUFFIX,
    PrometheusMetricsSink,
    metric_name,
)
from tests.fixtures import manifests, runners
from tests.fixtures.signing import Signer
from tests.unit.test_models_manager import DECLARED


def test_o2_suffixes_are_stable_contract_names() -> None:
    assert O2_LOAD_SECONDS_SUFFIX == "load_seconds"
    assert O2_WEIGHT_BYTES_SUFFIX == "weight_bytes"
    assert O2_KV_OCCUPANCY_AT_LOAD_SUFFIX == "kv_pool_occupancy_at_load_bytes"
    assert metric_name("plugins", O2_LOAD_SECONDS_SUFFIX) == LOAD_SECONDS
    assert metric_name("plugins", O2_WEIGHT_BYTES_SUFFIX) == WEIGHT_BYTES
    assert metric_name("plugins", O2_KV_OCCUPANCY_AT_LOAD_SUFFIX) == KV_OCCUPANCY_AT_LOAD


@pytest.mark.asyncio
async def test_o2_metrics_are_emitted_on_successful_load(tmp_path: Path) -> None:
    """Arch Rev O2: duration, weight-by-digest, KV occupancy-at-load — labelled by digest."""
    metrics = PrometheusMetricsSink()
    raw = manifests.valid_bytes()
    signer = Signer.generate()
    directory = tmp_path / "genius"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.yaml").write_bytes(raw)
    (directory / "model.yaml.minisig").write_bytes(signer.sign(raw))
    digest = compute_digest(raw)
    clock = FakeClock()
    registry = PluginRegistry(
        FilesystemPluginSource(tmp_path), signer.verifier(), metrics, require_signatures=True
    )
    memory = InMemoryBudgetManager(
        BudgetPolicy(
            total_device_bytes=gib(64),
            reserve_bytes=gib(1),
            kv_pool_bytes=gib(16),
            lease_ttl=Millis(300_000),
            max_leases=8,
            overrun_tolerance_pct=5.0,
            max_tenant_share_pct=100.0,
        ),
        clock,
        metrics,
    )
    scripted = runners.honest(digest, DECLARED)

    async def factory(requested: object) -> ModelRunner:
        del requested
        return scripted

    manager = ModelManager(
        registry,
        InMemoryAliasTable(metrics),
        ResidencyMachine(clock, metrics),
        memory,
        factory,
        clock,
        metrics,
        policy=ManagerPolicy(),
    )
    await manager.start()
    unwrap(await manager.enable(digest))

    payload, _ = metrics.render()
    text = payload.decode()
    assert "spark_plugins_load_seconds" in text
    assert "spark_plugins_weight_bytes" in text
    assert "spark_plugins_kv_pool_occupancy_at_load_bytes" in text
    assert str(digest) in text
    # Prometheus may render large gauges in scientific notation; parse the labelled sample.
    weight_line = next(
        line
        for line in text.splitlines()
        if line.startswith("spark_plugins_weight_bytes{") and str(digest) in line
    )
    value = float(weight_line.rsplit(" ", 1)[-1])
    assert value == float(int(DECLARED))
