"""OR-bias tests — heuristic web/ground must not be dropped."""

from __future__ import annotations

import pytest
from sil.analyze import analyze
from sil.dto.intent import IntentDecision
from sil.dto.request import BudgetHints, IngressEnvelope, ModeFlags
from sil.dto.session import SessionContext
from sil.intent import classify


def _analyzed(message: str, *, web: bool | None = None) -> object:
    ingress = IngressEnvelope(
        message=message,
        locale="en",
        conversation_id="c",
        attachments=(),
        ui_surface="chat",
        mode_flags=ModeFlags(web_enabled=web, ground_enabled=None),
        budget_hints=BudgetHints(),
    )
    return analyze(
        ingress,
        SessionContext("t", "corporate", "u", ("chat:write",)),
    )


def test_or_bias_keeps_heuristic_web_when_spark_says_no(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SIL_INTENT_USE_SPARK", "1")

    class NoWebSpark:
        def classify_structured(self, req: object) -> IntentDecision:
            del req
            return IntentDecision(
                intent="chat",
                confidence=0.8,
                evidence_tags=("spark:chat",),
                web_hint=False,
                ground_hint=False,
                source="spark_fast",
            )

    # Ambiguous surface (chat) so spark path can run; message needs web.
    out = classify(
        _analyzed("What is the latest LME copper price today?"),
        spark=NoWebSpark(),  # type: ignore[arg-type]
    )
    assert out.web_hint is True
    assert "or_bias:web" in out.evidence_tags


def test_or_bias_explicit_flag() -> None:
    out = classify(_analyzed("hello", web=True))  # type: ignore[arg-type]
    assert out.web_hint is True
