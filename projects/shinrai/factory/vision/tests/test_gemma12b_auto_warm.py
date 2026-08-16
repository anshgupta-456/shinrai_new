"""Gemma 12B auto-warm — cold_ok, unlike 26B warm_required."""
from __future__ import annotations

import asyncio

import gemma12b_auto_warm as g12


def test_plane_default_sidecar(monkeypatch):
    monkeypatch.delenv("FACTORY_12B_PLANE", raising=False)
    assert g12.plane() == "sidecar"
    assert g12.residency_policy() == "cold_ok_auto_warm"


def test_plane_spark_disables_auto_warm(monkeypatch):
    monkeypatch.setenv("FACTORY_12B_PLANE", "spark")
    monkeypatch.delenv("FACTORY_12B_VISION_URL", raising=False)
    monkeypatch.delenv("FACTORY_SPARK_URL", raising=False)
    monkeypatch.delenv("SHINRAI_SPARK_URL", raising=False)
    assert g12.plane() == "spark"
    assert g12.residency_policy() == "spark_warm_auxiliary"
    assert g12.auto_warm_enabled() is False
    assert "8900" in g12.gemma12b_base()


def test_ensure_skips_when_already_warm(monkeypatch):
    async def _warm(_url=None):
        return True

    monkeypatch.setattr(g12, "probe_gemma12b", _warm)
    assert asyncio.run(g12.ensure_gemma12b_warm(reason="test")) is True


def test_ensure_false_when_auto_warm_disabled(monkeypatch):
    async def _cold(_url=None):
        return False

    monkeypatch.setattr(g12, "probe_gemma12b", _cold)
    monkeypatch.setattr(g12, "AUTO_WARM", False)
    monkeypatch.setattr(g12, "auto_warm_enabled", lambda: False)
    assert asyncio.run(g12.ensure_gemma12b_warm(reason="test")) is False
