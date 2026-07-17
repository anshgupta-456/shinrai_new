"""Metrics layer — score PASS predictions; dispatch by golden_kind.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from .base import (
    Metric,
    MetricResult,
    aggregate_metrics,
    available_metrics,
    build_metrics,
    register,
)

__all__ = [
    "Metric",
    "MetricResult",
    "build_metrics",
    "aggregate_metrics",
    "available_metrics",
    "register",
]
