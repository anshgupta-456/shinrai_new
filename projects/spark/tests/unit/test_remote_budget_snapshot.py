"""Remote engine SNAPSHOT → control-plane SPARK-LEDGER status gauges."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from spark.common.clock import SystemClock
from spark.common.context import Deadline, WorkloadClass
from spark.common.ids import TenantId
from spark.common.result import Ok
from spark.common.units import Bytes, Millis, Nanos
from spark.gateway.app import SparkDependencies, create_app
from spark.gateway.middleware.identity import FakeIdentityProvider
from spark.interfaces.engine import EngineState, Frame, FrameKind
from spark.interfaces.memory import PoolId, ReservationRequest
from spark.memory.remote import RemoteBudgetClient
from spark.memory.snapshot import MemorySnapshot, PoolUsage
from spark.observability.status_report import StatusSources, build_status_report
from tests.fixtures.engine import start_fake_engine


def test_memory_snapshot_wire_roundtrip() -> None:
    snap = MemorySnapshot(
        total=Bytes(1000),
        reserve=Bytes(100),
        allocatable=Bytes(900),
        outstanding=Bytes(250),
        pools={
            PoolId.KV: PoolUsage(
                pool=PoolId.KV, ceiling=Bytes(500), outstanding=Bytes(200), leases=2
            ),
            PoolId.WEIGHTS: PoolUsage(
                pool=PoolId.WEIGHTS, ceiling=Bytes(400), outstanding=Bytes(50), leases=1
            ),
        },
        leases=3,
        tenants=1,
        oldest_lease_age=Millis(12),
        captured_at_ns=Nanos(99),
    )
    rebuilt = MemorySnapshot.from_wire(snap.to_wire())
    assert int(rebuilt.total) == 1000
    assert int(rebuilt.pools[PoolId.KV].outstanding) == 200
    assert int(rebuilt.pools[PoolId.WEIGHTS].ceiling) == 400
    assert rebuilt.leases == 3


@pytest.mark.asyncio
async def test_snapshot_frame_direct() -> None:
    clock = SystemClock()
    engine = await start_fake_engine(clock=clock)
    try:
        reply = await engine.channel.call(
            Frame(correlation="snap-1", kind=FrameKind.SNAPSHOT, payload={}),
            Deadline.after(clock, Millis(5_000)),
        )
        assert reply.kind is FrameKind.RESULT
        assert "pools" in reply.payload
        assert "kv" in reply.payload["pools"]
    finally:
        await engine.aclose()


@pytest.mark.asyncio
async def test_remote_budget_refresh_snapshot_populates_ledger() -> None:
    clock = SystemClock()
    engine = await start_fake_engine(clock=clock)
    try:
        client = RemoteBudgetClient(engine.channel, clock, call_timeout=Millis(5_000))
        assert client.snapshot() is None

        outcome = await client.try_reserve(
            ReservationRequest(
                tenant=TenantId("t1"),
                pool=PoolId.KV,
                requested=Bytes(1024 * 1024),
                workload=WorkloadClass.INTERACTIVE,
                ttl=Millis(60_000),
            )
        )
        assert isinstance(outcome, Ok)

        snap = await client.refresh_snapshot()
        assert snap is not None
        assert client.snapshot() is snap
        assert int(snap.pools[PoolId.KV].outstanding) >= 1024 * 1024
        assert int(snap.total) > 0

        report = build_status_report(
            StatusSources(
                engine_state=lambda: EngineState.DEVICE_READY,
                memory_snapshot=client.snapshot,
                queue_depths=lambda: {},
                pending_completions=lambda: 0,
                list_aliases=lambda: (),
                alias_digest=lambda _a: None,
                residency_records=lambda: (),
                request_path_residency=True,
                resource_config=lambda: {
                    "physical_hbm_bytes": None,
                    "spark_managed_capacity_bytes": int(snap.total),
                    "external_reserved_capacity_bytes": 0,
                    "safety_reserve_bytes": int(snap.reserve),
                },
            )
        )
        assert report["budget"]["capability"] == "ledger"
        assert report["resources"]["kv_capacity_bytes"]["provenance"] == "SPARK-LEDGER"
        assert report["resources"]["kv_reserved_bytes"]["value"] == int(
            snap.pools[PoolId.KV].outstanding
        )
        assert report["resources"]["weights_available_bytes"]["provenance"] == "SPARK-LEDGER"
        assert report["resources"]["hardware_utilization"]["provenance"] == "UNAVAILABLE"
    finally:
        await engine.aclose()


@pytest.mark.asyncio
async def test_status_route_refreshes_remote_snapshot() -> None:
    clock = SystemClock()
    engine = await start_fake_engine(clock=clock)
    try:
        client = RemoteBudgetClient(engine.channel, clock, call_timeout=Millis(5_000))

        class _NullAdmission:
            pass

        class _NullHealth:
            pass

        class _NullCompletions:
            def pending_count(self) -> int:
                return 0

        class _NullMetrics:
            def render(self) -> tuple[bytes, str]:
                return b"# disabled\n", "text/plain; version=0.0.4"

        sources = StatusSources(
            engine_state=lambda: EngineState.DEVICE_READY,
            memory_snapshot=client.snapshot,
            queue_depths=lambda: {},
            pending_completions=lambda: 0,
            list_aliases=lambda: (),
            alias_digest=lambda _a: None,
            residency_records=lambda: (),
            request_path_residency=True,
            resource_config=lambda: {
                "physical_hbm_bytes": None,
                "spark_managed_capacity_bytes": 16 * 1024**3,
                "external_reserved_capacity_bytes": 0,
                "safety_reserve_bytes": 2 * 1024**3,
            },
        )
        deps = SparkDependencies(
            admission=_NullAdmission(),  # type: ignore[arg-type]
            health_registry=_NullHealth(),  # type: ignore[arg-type]
            metrics_sink=_NullMetrics(),  # type: ignore[arg-type]
            identity_provider=FakeIdentityProvider(),
            clock=clock,
            completions=_NullCompletions(),  # type: ignore[arg-type]
            model_manager_handle=None,
            engine_state=lambda: EngineState.DEVICE_READY,
            status_builder=lambda: build_status_report(sources),
            request_path_residency=True,
            admin_enabled=False,
            admin_requires_auth=False,
            max_body_bytes=1_000_000,
            max_inflight=10,
            request_timeout_ms=5_000,
            status_refresh=client.refresh_snapshot,
        )
        app = create_app(deps)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            resp = await http.get("/v1/status")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["budget"]["capability"] == "ledger"
        assert body["resources"]["kv_capacity_bytes"]["provenance"] == "SPARK-LEDGER"
        assert body["resources"]["kv_capacity_bytes"]["value"] is not None
    finally:
        await engine.aclose()
