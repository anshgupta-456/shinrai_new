"""B2: NullMetricsSink.render, status report, request-path residency helper."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from spark.common.ids import ModelAlias, ModelDigest, RequestId
from spark.common.result import Err, Ok
from spark.common.units import Bytes, Millis, Nanos
from spark.gateway.residency import ensure_alias_ready
from spark.interfaces.engine import EngineState
from spark.interfaces.memory import PoolId
from spark.interfaces.model_manager import EnableError, EnableFailure, RunnerHandle
from spark.memory.snapshot import MemorySnapshot, PoolUsage
from spark.observability.metrics import NullMetricsSink, PrometheusMetricsSink, metric_name
from spark.observability.status_report import StatusSources, build_status_report


def test_null_metrics_sink_renders() -> None:
    payload, content_type = NullMetricsSink().render()
    assert payload.startswith(b"# spark metrics disabled")
    assert "text/plain" in content_type


def test_prometheus_metrics_sink_still_renders() -> None:
    sink = PrometheusMetricsSink()
    sink.counter(metric_name("scheduler", "admissions_total"), {"outcome": "admit"}).inc()
    payload, content_type = sink.render()
    assert b"spark_scheduler_admissions_total" in payload
    assert "text/plain" in content_type


def test_status_report_ledger_only_gpu() -> None:
    snap = MemorySnapshot(
        total=Bytes(1000),
        reserve=Bytes(100),
        allocatable=Bytes(900),
        outstanding=Bytes(200),
        pools={
            PoolId.KV: PoolUsage(
                pool=PoolId.KV, ceiling=Bytes(500), outstanding=Bytes(100), leases=1
            )
        },
        leases=1,
        tenants=0,
        oldest_lease_age=Millis(0),
        captured_at_ns=Nanos(1),
    )

    class _Rec:
        digest = ModelDigest("sha256:" + "a" * 64)
        state = type("S", (), {"value": "ready"})()
        can_serve = True
        holds_memory = True
        generation = 1
        reason = "ready"
        since_ns = Nanos(1)
        lease = None

    report = build_status_report(
        StatusSources(
            engine_state=lambda: EngineState.SERVING,
            memory_snapshot=lambda: snap,
            queue_depths=lambda: {"interactive": 2, "bulk": 0, "maintenance": 0},
            pending_completions=lambda: 1,
            list_aliases=lambda: (ModelAlias("genius"),),
            alias_digest=lambda a: "sha256:abc" if a == ModelAlias("genius") else None,
            residency_records=lambda: (_Rec(),),
            request_path_residency=True,
        )
    )
    assert report["spark"]["alive"] is True
    assert report["spark"]["admission_possible"] is True
    assert report["gpu"]["capability"] == "ledger_only"
    assert report["gpu"]["temperature_c"] is None
    assert report["budget"]["outstanding_bytes"] == 200
    assert report["queues"]["total_depth"] == 2
    assert report["aliases"][0]["alias"] == "genius"
    assert "tenant" not in str(report).lower() or "tenants" in report["budget"]
    # no token/secret fields
    assert "token" not in str(report).lower()


def test_status_admission_possible_on_device_ready() -> None:
    """B1 remote plane uses DEVICE_READY; must not require EngineState.SERVING."""

    class _Rec:
        digest = ModelDigest("sha256:" + "c" * 64)
        state = type("S", (), {"value": "ready"})()
        can_serve = True
        holds_memory = True
        generation = 1
        reason = "ready"
        since_ns = Nanos(1)
        lease = None

    report = build_status_report(
        StatusSources(
            engine_state=lambda: EngineState.DEVICE_READY,
            memory_snapshot=lambda: None,
            queue_depths=lambda: {},
            pending_completions=lambda: 0,
            list_aliases=lambda: (ModelAlias("genius"),),
            alias_digest=lambda a: "sha256:x",
            residency_records=lambda: (_Rec(),),
            request_path_residency=True,
        )
    )
    assert report["spark"]["ready"] is True
    assert report["spark"]["admission_possible"] is True
    assert report["spark"]["engine_state"] == "device_ready"


@pytest.mark.asyncio
async def test_ensure_alias_ready_unknown() -> None:
    class _Mgr:
        async def ensure_ready(self, alias: ModelAlias):
            return Err(EnableError(failure=EnableFailure.UNKNOWN_DIGEST, code="unknown_alias"))

    resp = await ensure_alias_ready(
        manager=_Mgr(),  # type: ignore[arg-type]
        enabled=True,
        alias=ModelAlias("missing"),
        request_id=RequestId("01TESTREQUESTID000000000000"),
    )
    assert resp is not None
    assert resp.status_code == 404
    body = resp.body
    assert b"MODEL_RESIDENCY_UNAVAILABLE" in body


@pytest.mark.asyncio
async def test_ensure_alias_ready_capacity() -> None:
    class _Mgr:
        async def ensure_ready(self, alias: ModelAlias):
            return Err(
                EnableError(failure=EnableFailure.CAPACITY_EXCEEDED, code="max_llm_residents_exceeded")
            )

    resp = await ensure_alias_ready(
        manager=_Mgr(),  # type: ignore[arg-type]
        enabled=True,
        alias=ModelAlias("genius"),
        request_id=RequestId("01TESTREQUESTID000000000001"),
    )
    assert resp is not None
    assert resp.status_code == 503
    assert b"RESOURCE_EXHAUSTED" in resp.body


@pytest.mark.asyncio
async def test_ensure_alias_ready_ok() -> None:
    handle = RunnerHandle(
        digest=ModelDigest("sha256:" + "b" * 64),
        runner=object(),  # type: ignore[arg-type]
        fence=1,
    )

    class _Mgr:
        async def ensure_ready(self, alias: ModelAlias):
            return Ok(handle)

    resp = await ensure_alias_ready(
        manager=_Mgr(),  # type: ignore[arg-type]
        enabled=True,
        alias=ModelAlias("genius"),
        request_id=RequestId("01TESTREQUESTID000000000002"),
    )
    assert resp is None


@pytest.mark.asyncio
async def test_ensure_alias_ready_disabled_skips() -> None:
    class _Mgr:
        async def ensure_ready(self, alias: ModelAlias):
            raise AssertionError("must not be called when disabled")

    resp = await ensure_alias_ready(
        manager=_Mgr(),  # type: ignore[arg-type]
        enabled=False,
        alias=ModelAlias("genius"),
        request_id=RequestId("01TESTREQUESTID000000000003"),
    )
    assert resp is None


def test_no_product_ws_dependency_in_spark_b2_modules() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "spark"
    banned = ("shinrai.shristyverse.com", "shristyverse-win", "Product WS")
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for token in banned:
            assert token not in text, f"{path} contains forbidden {token!r}"


def test_wr_does_not_import_spark() -> None:
    """WR lives under Core BE workspace units — confirm no Spark package imports."""
    roots = [
        Path(__file__).resolve().parents[3] / "shinrai" / "BE" / "src",
        Path(__file__).resolve().parents[3] / "worker-runtime" / "src",
    ]
    offenders: list[str] = []
    scanned = 0
    for root in roots:
        if not root.is_dir():
            continue
        for path in list(root.rglob("*.py")) + list(root.rglob("*.ts")) + list(root.rglob("*.mts")):
            scanned += 1
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "from spark." in text or "import spark." in text or 'from "spark' in text:
                offenders.append(str(path))
    if scanned == 0:
        pytest.skip("WR/BE sources not present in this checkout")
    assert offenders == []


def test_sil_not_imported_by_spark() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "spark"
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "shinrai_inference" not in text
        assert "from sil " not in text
        assert "import sil" not in text
