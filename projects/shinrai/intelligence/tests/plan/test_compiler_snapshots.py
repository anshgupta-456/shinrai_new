"""Compiler snapshot tests per intent (P4-M4)."""

from __future__ import annotations

from sil.analyze import analyze
from sil.capabilities import CapabilityRegistry, plan_capabilities
from sil.dto.intent import INTENT_VALUES, IntentDecision
from sil.dto.request import AttachmentInput, BudgetHints, IngressEnvelope, ModeFlags
from sil.dto.session import SessionContext
from sil.intent import classify
from sil.plan import plan_preview, plan_workflow
from sil.recipes import RecipeCatalog
from sil.routing import ModelRouter


def _session(product: str = "corporate") -> SessionContext:
    return SessionContext("t", product, "u", ("chat:write",))  # type: ignore[arg-type]


def _analyze(
    message: str,
    *,
    ui: str = "chat",
    attachments: tuple[AttachmentInput, ...] = (),
    product: str = "corporate",
) -> object:
    return analyze(
        IngressEnvelope(
            message=message,
            locale="en",
            conversation_id="c1",
            attachments=attachments,
            ui_surface=ui,
            mode_flags=ModeFlags(),
            budget_hints=BudgetHints(),
        ),
        _session(product),
    )


def test_all_intents_compile() -> None:
    reg = CapabilityRegistry.load()
    recipes = RecipeCatalog.load()
    router = ModelRouter.load()
    for intent_name in sorted(INTENT_VALUES):
        req = _analyze("hello")
        if intent_name == "ocr_workflow":
            req = _analyze(
                "extract text",
                ui="ocr",
                attachments=(AttachmentInput("image/png", 10),),
            )
        if intent_name == "doc_qa":
            req = _analyze(
                "due date?",
                ui="doc",
                attachments=(AttachmentInput("application/pdf", 10, "d1"),),
            )
        if intent_name == "multi_doc_reason":
            req = _analyze(
                "compare",
                attachments=(
                    AttachmentInput("application/pdf", 1, "a"),
                    AttachmentInput("application/pdf", 1, "b"),
                ),
            )
        if intent_name == "search":
            req = _analyze("find files", ui="search")
        if intent_name == "tool_turn":
            req = _analyze("draft reply", ui="email")
        decision = IntentDecision(
            intent=intent_name,  # type: ignore[arg-type]
            confidence=0.95,
            evidence_tags=("test",),
            web_hint=False,
            ground_hint=intent_name == "rag_qa",
            source="rules",
        )
        cap = plan_capabilities(decision, req, registry=reg)  # type: ignore[arg-type]
        dag = plan_workflow(cap, req, decision, recipes=recipes, router=router)  # type: ignore[arg-type]
        assert dag.nodes
        assert dag.run_recipe_id
        assert all("/" not in ref.alias for ref in dag.routing_snapshot.values())
        assert not any("digest" in ref.alias.lower() for ref in dag.routing_snapshot.values())
        preview = plan_preview(dag, intent=decision, plan=cap)
        assert preview.recipe_id == dag.run_recipe_id


def test_chat_snapshot_ops() -> None:
    reg = CapabilityRegistry.load()
    req = _analyze("hi")
    decision = classify(req)  # type: ignore[arg-type]
    # Force chat
    decision = IntentDecision(
        intent="chat",
        confidence=0.9,
        evidence_tags=("t",),
        web_hint=False,
        ground_hint=False,
        source="rules",
    )
    cap = plan_capabilities(decision, req, registry=reg)  # type: ignore[arg-type]
    dag = plan_workflow(cap, req, decision)  # type: ignore[arg-type]
    assert dag.run_recipe_id == "chat.simple"
    assert [n.op for n in dag.nodes] == [
        "context.assemble",
        "spark.generate",
        "respond.stream",
    ]


def test_param_binding_locale_and_docs() -> None:
    reg = CapabilityRegistry.load()
    req = _analyze(
        "what is due?",
        ui="doc",
        attachments=(AttachmentInput("application/pdf", 1, "doc-9"),),
    )
    decision = IntentDecision(
        intent="doc_qa",
        confidence=0.95,
        evidence_tags=("t",),
        web_hint=False,
        ground_hint=True,
        source="rules",
    )
    cap = plan_capabilities(decision, req, registry=reg)  # type: ignore[arg-type]
    dag = plan_workflow(cap, req, decision)  # type: ignore[arg-type]
    index = next(n for n in dag.nodes if n.node_id == "index_check")
    assert index.inputs["doc_ids"] == ["doc-9"]
    assemble = next(n for n in dag.nodes if n.node_id == "assemble_query")
    assert assemble.inputs["locale"] == "en"
