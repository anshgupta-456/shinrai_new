"""Workflow planner — CapabilityPlan → ExecutionDAG (P4-M4).

Static recipes only. Rejects free-form LLM DAG input.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from sil.dto.capability import CapabilityPlan
from sil.dto.dag import DagNode, ExecutionDAG, WorkflowRecipe
from sil.dto.intent import Intent, IntentDecision
from sil.dto.plan_event import PlanPreview
from sil.dto.request import AnalyzedRequest
from sil.errors import ValidationError
from sil.plan.bindings import bind_params, choose_generate_alias, tool_allowlist_for
from sil.recipes import RecipeCatalog
from sil.routing import ModelRouter

_INTENT_RECIPE: dict[Intent, str] = {
    "chat": "chat.simple",
    "unknown": "chat.simple",
    "summarize": "chat.simple",
    "code_assist": "chat.simple",
    "rag_qa": "rag.hybrid_v1",
    "doc_qa": "doc.qa_v1",
    "ocr_workflow": "ocr.extract_v1",
    "search": "search.federated_v1",
    "tool_turn": "agent.tool_loop_v1",
    "agent_plan": "agent.tool_loop_v1",
    "multi_doc_reason": "multi_doc.map_reduce_v1",
}

_TEMPLATE = re.compile(r"\{\{(\w+)\}\}")


def select_recipe(intent: IntentDecision, plan: CapabilityPlan) -> tuple[str, str]:
    """Pick recipe_id + version (latest) from intent; may upgrade when RAG caps present."""
    recipe_id = _INTENT_RECIPE[intent.intent]
    # Summarize with grounding → prefer RAG recipe when capability present.
    if intent.intent == "summarize" and "rag.hybrid_retrieve" in plan.capability_ids:
        recipe_id = "rag.hybrid_v1"
    if (
        intent.intent == "chat"
        and "rag.hybrid_retrieve" in plan.capability_ids
        and intent.ground_hint
    ):
        recipe_id = "rag.hybrid_v1"
    return recipe_id, "1"


def compile_recipe(recipe: WorkflowRecipe, params: dict[str, object]) -> tuple[DagNode, ...]:
    """Instantiate recipe nodes with bound params. No free-form nodes accepted."""
    nodes: list[DagNode] = []
    for node in recipe.nodes:
        inputs = _subst(copy.deepcopy(node.inputs), params)
        nodes.append(
            DagNode(
                node_id=node.node_id,
                op=node.op,
                deps=node.deps,
                inputs=inputs,
                budget=node.budget,
                degrade_alternate=node.degrade_alternate,
                idempotency_key_template=node.idempotency_key_template,
            )
        )
    return tuple(nodes)


def plan_workflow(
    plan: CapabilityPlan,
    req: AnalyzedRequest,
    intent: IntentDecision,
    *,
    recipes: RecipeCatalog | None = None,
    router: ModelRouter | None = None,
    free_form_dag: object | None = None,
) -> ExecutionDAG:
    """Compile CapabilityPlan → ExecutionDAG via static recipe catalog."""
    if free_form_dag is not None:
        raise ValidationError(
            "sil.plan.free_form_forbidden",
            "LLM-authored / free-form DAGs are forbidden until post-M9",
            field="free_form_dag",
        )
    if not isinstance(plan, CapabilityPlan):
        raise ValidationError(
            "sil.plan.invalid_plan",
            "plan must be a CapabilityPlan",
            field="plan",
        )
    if not isinstance(req, AnalyzedRequest) or not isinstance(intent, IntentDecision):
        raise ValidationError(
            "sil.plan.invalid_args",
            "req/intent types invalid",
        )

    catalog = recipes or RecipeCatalog.load()
    model_router = router or ModelRouter.load()
    recipe_id, version = select_recipe(intent, plan)
    recipe = catalog.get(recipe_id, version)

    missing = [c for c in recipe.required_capabilities if c not in plan.capability_ids]
    if missing:
        raise ValidationError(
            "sil.plan.missing_capabilities",
            f"recipe {recipe_id} requires capabilities not in plan: {missing}",
            field="capability_ids",
        )

    # OCR safety: ocr.extract_v1 must not schedule spark.ocr by default.
    if recipe_id == "ocr.extract_v1":
        for n in recipe.nodes:
            if n.op == "spark.ocr":
                raise ValidationError(
                    "sil.plan.spark_ocr_forbidden",
                    "ocr.extract_v1 must not use spark.ocr by default",
                    field="op",
                )

    generate_alias = choose_generate_alias(intent, recipe.default_generate_alias)
    allowlist = tool_allowlist_for(req.session.product)
    params = bind_params(
        req,
        intent,
        generate_alias=generate_alias,
        tool_allowlist=allowlist,
    )
    nodes = compile_recipe(recipe, params)

    used_aliases = _collect_aliases(nodes, generate_alias=generate_alias)
    routing = model_router.snapshot(used_aliases)

    return ExecutionDAG(
        run_recipe_id=recipe.recipe_id,
        recipe_version=recipe.version,
        nodes=nodes,
        routing_snapshot=routing,
        tool_allowlist=allowlist,
    )


def plan_preview(
    dag: ExecutionDAG,
    *,
    intent: IntentDecision,
    plan: CapabilityPlan,
) -> PlanPreview:
    return PlanPreview.from_dag(
        dag=dag,
        intent=intent.intent,
        capability_ids=plan.capability_ids,
    )


def _subst(value: Any, params: dict[str, object]) -> Any:
    if isinstance(value, str):

        def repl(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in params:
                raise ValidationError(
                    "sil.plan.unbound_param",
                    f"unbound template param {key!r}",
                    field=key,
                )
            bound = params[key]
            if isinstance(bound, (list, tuple)):
                return ",".join(str(x) for x in bound)
            return str(bound)

        if value.startswith("{{") and value.endswith("}}") and value.count("{{") == 1:
            key = value[2:-2].strip()
            if key not in params:
                raise ValidationError(
                    "sil.plan.unbound_param",
                    f"unbound template param {key!r}",
                    field=key,
                )
            return params[key]
        return _TEMPLATE.sub(repl, value)
    if isinstance(value, list):
        return [_subst(v, params) for v in value]
    if isinstance(value, dict):
        return {k: _subst(v, params) for k, v in value.items()}
    return value


def _collect_aliases(nodes: tuple[DagNode, ...], *, generate_alias: str) -> set[str]:
    used = {generate_alias}
    for n in nodes:
        alias = n.inputs.get("model_alias")
        if isinstance(alias, str) and alias.strip():
            used.add(alias.strip())
    # Always include embed/rerank if those ops present.
    for n in nodes:
        if n.op == "spark.embed":
            used.add("embed")
        if n.op == "spark.rerank":
            used.add("rerank")
        if n.op == "spark.ocr":
            used.add("spark_ocr")
    return used
