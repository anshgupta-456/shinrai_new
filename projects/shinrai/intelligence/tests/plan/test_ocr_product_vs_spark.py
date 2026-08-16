"""OCR recipe must use product.ocr, not spark.ocr (OAD-P4-3)."""

from __future__ import annotations

import pytest
from sil.analyze import analyze
from sil.capabilities import CapabilityRegistry, plan_capabilities
from sil.dto.intent import IntentDecision
from sil.dto.request import AttachmentInput, BudgetHints, IngressEnvelope, ModeFlags
from sil.dto.session import SessionContext
from sil.errors import ValidationError
from sil.plan import plan_workflow


def test_ocr_extract_uses_product_ocr_only() -> None:
    req = analyze(
        IngressEnvelope(
            message="extract text",
            locale="en",
            conversation_id="c",
            attachments=(AttachmentInput("image/png", 100),),
            ui_surface="ocr",
            mode_flags=ModeFlags(),
            budget_hints=BudgetHints(),
        ),
        SessionContext("t", "corporate", "u", ("chat:write",)),
    )
    decision = IntentDecision(
        intent="ocr_workflow",
        confidence=0.95,
        evidence_tags=("t",),
        web_hint=False,
        ground_hint=False,
        source="rules",
    )
    cap = plan_capabilities(decision, req, registry=CapabilityRegistry.load())
    dag = plan_workflow(cap, req, decision)
    assert dag.run_recipe_id == "ocr.extract_v1"
    ops = [n.op for n in dag.nodes]
    assert "product.ocr" in ops
    assert "spark.ocr" not in ops


def test_missing_capability_fails() -> None:
    from sil.dto.capability import CapabilityPlan, PlanConstraints

    req = analyze(
        IngressEnvelope(
            message="hi",
            locale="en",
            conversation_id="c",
            attachments=(),
            ui_surface="chat",
            mode_flags=ModeFlags(),
            budget_hints=BudgetHints(),
        ),
        SessionContext("t", "corporate", "u", ("chat:write",)),
    )
    decision = IntentDecision(
        intent="rag_qa",
        confidence=0.9,
        evidence_tags=("t",),
        web_hint=False,
        ground_hint=True,
        source="rules",
    )
    # Empty plan — missing rag capabilities.
    empty = CapabilityPlan(
        capability_ids=frozenset({"spark.generate"}),
        constraints=PlanConstraints(),
        forbidden_removed=(),
        flags_applied=(),
        registry_version="v1",
    )
    with pytest.raises(ValidationError) as exc:
        plan_workflow(empty, req, decision)
    assert exc.value.code == "sil.plan.missing_capabilities"


def test_free_form_dag_rejected() -> None:
    req = analyze(
        IngressEnvelope(
            message="hi",
            locale="en",
            conversation_id="c",
            attachments=(),
            ui_surface="chat",
            mode_flags=ModeFlags(),
            budget_hints=BudgetHints(),
        ),
        SessionContext("t", "corporate", "u", ("chat:write",)),
    )
    decision = IntentDecision(
        intent="chat",
        confidence=0.9,
        evidence_tags=("t",),
        web_hint=False,
        ground_hint=False,
        source="rules",
    )
    cap = plan_capabilities(decision, req, registry=CapabilityRegistry.load())
    with pytest.raises(ValidationError) as exc:
        plan_workflow(cap, req, decision, free_form_dag={"nodes": []})
    assert exc.value.code == "sil.plan.free_form_forbidden"
