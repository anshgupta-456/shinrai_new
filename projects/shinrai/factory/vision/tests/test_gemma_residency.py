"""Gemma residency policy — warm_required, never Qwen-style auto-start."""
from __future__ import annotations

import asyncio

import gemma_residency as gr


def test_policy_default_warm_required(monkeypatch):
    monkeypatch.delenv("FACTORY_GEMMA_ALLOW_COLD_START", raising=False)
    assert gr.residency_policy() == "warm_required"
    assert gr.residency_health_payload("warm")["qwen_residency_policy"] == "cold_ok_auto_warm"


def test_ensure_gemma_warm_does_not_start_when_cold(monkeypatch):
    monkeypatch.setenv("FACTORY_GEMMA_ALLOW_COLD_START", "0")

    async def _cold(_url=None):
        return "cold"

    monkeypatch.setattr(gr, "probe_gemma", _cold)
    assert asyncio.run(gr.ensure_gemma_warm(reason="test")) is False


def test_ensure_gemma_warm_true_when_already_warm(monkeypatch):
    async def _warm(_url=None):
        return "warm"

    monkeypatch.setattr(gr, "probe_gemma", _warm)
    assert asyncio.run(gr.ensure_gemma_warm(reason="test")) is True
