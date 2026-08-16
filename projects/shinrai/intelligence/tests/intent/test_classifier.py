"""P4-M2 intent classifier tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sil.analyze import analyze
from sil.dto.intent import IntentDecision
from sil.dto.request import (
    AttachmentInput,
    BudgetHints,
    IngressEnvelope,
    ModeFlags,
)
from sil.dto.session import SessionContext
from sil.errors import ValidationError
from sil.intent import classify
from sil.intent.prompts import fast_model_alias
from sil.intent.sanitize import assert_no_digest_fields, parse_intent_decision

ROOT = Path(__file__).resolve().parents[2]
LABELED = ROOT / "testdata" / "intent" / "labeled_en_ja.jsonl"


def _session(**kw: object) -> SessionContext:
    return SessionContext(
        tenant_id=str(kw.get("tenant_id", "t1")),
        product=kw.get("product", "corporate"),  # type: ignore[arg-type]
        user_id=str(kw.get("user_id", "u1")),
        auth_scopes=tuple(kw.get("auth_scopes", ("chat:write",))),  # type: ignore[arg-type]
    )


def _req(
    message: str,
    *,
    ui_surface: str = "chat",
    locale: str = "en",
    attachments: tuple[AttachmentInput, ...] = (),
    web: bool | None = None,
    ground: bool | None = None,
) -> object:
    ingress = IngressEnvelope(
        message=message,
        locale=locale,
        conversation_id="c1",
        attachments=attachments,
        ui_surface=ui_surface,
        mode_flags=ModeFlags(web_enabled=web, ground_enabled=ground),
        budget_hints=BudgetHints(),
    )
    return analyze(ingress, _session())


def test_rules_beat_ambiguous_spark(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTENT_USE_SPARK", "1")

    class EvilSpark:
        def classify_structured(self, req: object) -> IntentDecision:
            del req
            return IntentDecision(
                intent="chat",
                confidence=0.99,
                evidence_tags=("spark:wrong",),
                web_hint=False,
                ground_hint=False,
                source="spark_fast",
            )

    req = _req(
        "due date?",
        ui_surface="doc",
        attachments=(AttachmentInput("application/pdf", 10, "d1"),),
    )
    # Rules run first; spark is not consulted when rule matches.
    out = classify(req, spark=EvilSpark())  # type: ignore[arg-type]
    assert out.intent == "doc_qa"
    assert out.source == "rules"
    assert "digest" not in decision_public(out)


def test_pdf_extract_scan_routes_to_ocr_workflow() -> None:
    """Live smoke bug: PDF + extract/scan was doc_qa (embed/rerank) instead of product OCR."""
    out = classify(
        _req(
            "Extract text from this scan",
            attachments=(AttachmentInput("application/pdf", 1024, "doc-1"),),
        )
    )
    assert out.intent == "ocr_workflow"
    assert out.source == "rules"


def test_spark_fail_soft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTENT_USE_SPARK", "1")

    class Down:
        def classify_structured(self, req: object) -> IntentDecision:
            del req
            raise RuntimeError("spark down")

    out = classify(_req("Hello there"), spark=Down())  # type: ignore[arg-type]
    assert out.intent in {"chat", "unknown"}
    assert "spark:fail_soft" in out.evidence_tags


def test_no_digest_in_decision() -> None:
    out = classify(_req("hi"))
    public = decision_public(out)
    assert_no_digest_fields(public, where="test")
    with pytest.raises(ValidationError) as exc:
        parse_intent_decision(
            {
                "intent": "chat",
                "confidence": 0.9,
                "evidence_tags": [],
                "web_hint": False,
                "ground_hint": False,
                "model_digest": "abc",
            },
            default_source="spark_fast",
        )
    assert exc.value.code == "sil.intent.digest_forbidden"


def test_fast_alias_rejects_digest_shaped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_MODEL_ALIAS_FAST", "sha256deadbeef")
    # Still returns a safe alias (not a digest path).
    assert fast_model_alias() == "fast"
    monkeypatch.setenv("SIL_MODEL_ALIAS_FAST", "fast")
    assert fast_model_alias() == "fast"


def test_low_confidence_risky_becomes_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTENT_CONFIDENCE_CLARIFY", "0.9")
    monkeypatch.setenv("SIL_INTENT_USE_SPARK", "0")
    # Heuristic rag ~0.68 < 0.9 → unknown
    out = classify(_req("Cite sources from the knowledge base contract"))
    assert out.intent == "unknown"
    assert "policy:low_confidence_clarify" in out.evidence_tags


def test_labeled_corpus_baseline() -> None:
    rows = [json.loads(line) for line in LABELED.read_text(encoding="utf-8").splitlines() if line]
    hits = 0
    intent_rows = 0
    for row in rows:
        atts = tuple(
            AttachmentInput(
                mime_type=a["mime_type"],
                size=int(a["size"]),
                doc_id=a.get("doc_id"),
            )
            for a in row.get("attachments", [])
        )
        out = classify(
            _req(
                row["message"],
                ui_surface=row.get("ui_surface", "chat"),
                locale=row.get("locale", "en"),
                attachments=atts,
            )
        )
        if "expect_intent" in row:
            intent_rows += 1
            if out.intent == row["expect_intent"]:
                hits += 1
        if row.get("expect_ground") is True:
            assert out.ground_hint is True
        if row.get("expect_web") is True:
            assert out.web_hint is True
    # Acceptance: ≥ heuristic baseline — require strong hit rate on labeled intents.
    assert intent_rows > 0
    assert hits / intent_rows >= 0.85, f"hits={hits}/{intent_rows}"


def decision_public(d: IntentDecision) -> dict[str, object]:
    return {
        "intent": d.intent,
        "confidence": d.confidence,
        "evidence_tags": list(d.evidence_tags),
        "web_hint": d.web_hint,
        "ground_hint": d.ground_hint,
        "source": d.source,
    }
