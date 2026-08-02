"""Baseline load / compare / regression gate (P4-M9)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def default_baseline_path() -> Path:
    env = os.environ.get("SIL_EVAL_BASELINE_PATH", "").strip()
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "testdata" / "eval" / "baselines.json"


def load_baselines(path: Path | None = None) -> dict[str, Any]:
    p = path or default_baseline_path()
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("baselines must be object")
    return raw


def compare_to_baseline(
    scores: dict[str, float],
    baselines: dict[str, Any],
    *,
    profile: str = "cpu",
) -> tuple[dict[str, float], list[str]]:
    """
    Return (delta, regressions). Regression if score < min_scores[key].
    """
    mins = dict(baselines.get("min_scores") or {})
    recorded = dict((baselines.get("profiles") or {}).get(profile, {}).get("scores") or {})
    delta: dict[str, float] = {}
    regressions: list[str] = []
    for key, score in scores.items():
        recorded_raw = recorded.get(key, mins.get(key, 0.0))
        if recorded_raw is None:
            recorded_raw = 0.0
        base = float(recorded_raw)
        delta[key] = score - base
        floor_raw = mins.get(key, 0.0)
        floor = float(floor_raw if floor_raw is not None else 0.0)
        if score + 1e-9 < floor:
            regressions.append(f"{key}:{score:.4f}<{floor:.4f}")
    return delta, regressions


def assert_no_regression(
    scores: dict[str, float],
    baselines: dict[str, Any],
    *,
    profile: str,
) -> None:
    _, regs = compare_to_baseline(scores, baselines, profile=profile)
    if regs:
        raise AssertionError("eval regression: " + "; ".join(regs))
