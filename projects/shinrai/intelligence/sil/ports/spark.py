"""Spark port protocol for classify-only generate (stub until M5 SparkClient)."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from sil.dto.intent import IntentDecision
from sil.dto.request import AnalyzedRequest


@runtime_checkable
class SparkClassifyPort(Protocol):
    """Narrow port: structured classify via Spark `fast` alias only.

    Implementations must:
    - call public Spark HTTP only (never import `spark` packages)
    - pass model **alias** names only (never digests)
    - return IntentDecision-compatible data with no digest fields
    - raise on transport/parse failure so the hybrid classifier can fail soft
    """

    def classify_structured(self, req: AnalyzedRequest) -> IntentDecision:
        """Return a structured IntentDecision or raise."""
        ...
