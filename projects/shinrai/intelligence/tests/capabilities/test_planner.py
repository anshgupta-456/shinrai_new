"""Capability planner tests."""

from __future__ import annotations

from sil.analyze import analyze
from sil.capabilities import CapabilityRegistry, plan_capabilities
from sil.dto.intent import INTENT_VALUES, IntentDecision
from sil.dto.request import AttachmentInput, BudgetHints, IngressEnvelope, ModeFlags
from sil.dto.session import SessionContext


def _req(
    message: str = "hello",
    *,
    product: str = "corporate",
    ui_surface: str = "chat",
    attachments: tuple[AttachmentInput, ...] = (),
    prior: str | None = None,
) -> object:
    return analyze(
        IngressEnvelope(
            message=message,
            locale="en",
            conversation_id="c1",
            attachments=attachments,
            ui_surface=ui_surface,
            mode_flags=ModeFlags(),
            budget_hints=BudgetHints(),
            prior_summary_pointer=prior,
        ),
        SessionContext("t", product, "u", ("chat:write",)),  # type: ignore[arg-type]
    )


def _decision(intent: str, *, web: bool = False, ground: bool = False) -> IntentDecision:
    return IntentDecision(
        intent=intent,  # type: ignore[arg-type]
        confidence=0.9,
        evidence_tags=("test",),
        web_hint=web,
        ground_hint=ground,
        source="rules",
    )


def test_all_intents_map_to_plans() -> None:
    reg = CapabilityRegistry.load()
    req = _req()
    for intent in sorted(INTENT_VALUES):
        plan = plan_capabilities(_decision(intent), req, registry=reg)  # type: ignore[arg-type]
        assert len(plan.capability_ids) >= 1
        assert "spark.generate" in plan.capability_ids or intent == "ocr_workflow"
        # ocr_workflow also has generate
        assert "spark.generate" in plan.capability_ids


def test_ocr_adds_product_not_spark() -> None:
    reg = CapabilityRegistry.load()
    req = _req(
        "extract text",
        ui_surface="ocr",
        attachments=(AttachmentInput("image/png", 100),),
    )
    plan = plan_capabilities(_decision("ocr_workflow"), req, registry=reg)
    assert "product.ocr" in plan.capability_ids
    assert "spark.ocr" not in plan.capability_ids


def test_image_attachment_on_doc_adds_product_ocr() -> None:
    reg = CapabilityRegistry.load()
    req = _req(
        "what is this",
        ui_surface="doc",
        attachments=(AttachmentInput("image/jpeg", 50, "d1"),),
    )
    plan = plan_capabilities(_decision("doc_qa"), req, registry=reg)
    assert "product.ocr" in plan.capability_ids
    assert "spark.ocr" not in plan.capability_ids


def test_web_flag_adds_web_research() -> None:
    reg = CapabilityRegistry.load()
    plan = plan_capabilities(_decision("chat", web=True), _req(), registry=reg)
    assert "web_research" in plan.capability_ids


def test_rag_expands_requires() -> None:
    reg = CapabilityRegistry.load()
    plan = plan_capabilities(_decision("rag_qa"), _req(), registry=reg)
    assert "rag.hybrid_retrieve" in plan.capability_ids
    assert "spark.embed" in plan.capability_ids
    assert "spark.rerank" in plan.capability_ids
    assert "gbrain.search" in plan.capability_ids
    assert plan.constraints.citation_required is True


def test_memory_from_prior_summary() -> None:
    reg = CapabilityRegistry.load()
    plan = plan_capabilities(_decision("chat"), _req(prior="sum:1"), registry=reg)
    assert "memory.recall" in plan.capability_ids
