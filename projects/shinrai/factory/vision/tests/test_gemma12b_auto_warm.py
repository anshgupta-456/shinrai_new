"""Gemma 12B auto-warm — cold_ok, unlike 26B warm_required."""
from __future__ import annotations

import asyncio

import gemma12b_auto_warm as g12


def test_policy_is_cold_ok():
    assert g12.residency_policy() == "cold_ok_auto_warm"
    assert g12.residency_health_payload(warm=False)["gemma12b_residency"] == "cold"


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
