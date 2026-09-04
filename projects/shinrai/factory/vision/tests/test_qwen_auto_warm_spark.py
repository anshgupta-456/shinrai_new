"""Spark-managed VLM warm must promote via the gateway, not only probe :8083."""

from __future__ import annotations

import pytest

import qwen_auto_warm as warm


@pytest.mark.asyncio
async def test_spark_managed_warm_calls_factory_vlm_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FACTORY_QWEN9B_VL_URL", "http://host.docker.internal:8083/v1")
    monkeypatch.setenv("SHINRAI_SPARK_URL", "http://host.docker.internal:8900")
    called: list[str] = []

    async def fake_ready(*, timeout_s: float = 600.0) -> tuple[bool, str]:
        called.append(f"timeout={timeout_s}")
        return True, "factory_vlm_ready:ready"

    monkeypatch.setattr(
        "factory_vlm_spark.ensure_factory_vlm_ready",
        fake_ready,
    )

    assert await warm.ensure_qwen9b_warm(reason="unit") is True
    assert called == ["timeout=600.0"]


@pytest.mark.asyncio
async def test_spark_managed_warm_false_when_promote_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FACTORY_QWEN9B_VL_URL", "http://127.0.0.1:8083/v1")
    monkeypatch.setenv("FACTORY_SPARK_URL", "http://127.0.0.1:8900")

    async def fake_ready(*, timeout_s: float = 600.0) -> tuple[bool, str]:
        return False, "factory_vlm_alias_unbound"

    monkeypatch.setattr(
        "factory_vlm_spark.ensure_factory_vlm_ready",
        fake_ready,
    )

    assert await warm.ensure_qwen9b_warm(reason="unit") is False
