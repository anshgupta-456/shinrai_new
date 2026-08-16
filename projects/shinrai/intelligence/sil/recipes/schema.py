"""Recipe YAML schema validation (P4-M4)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from sil.dto.dag import NODE_OPS, DagNode, NodeBudget, NodeOp, WorkflowRecipe
from sil.errors import ValidationError


def parse_recipe(raw: Mapping[str, Any], *, source: str) -> WorkflowRecipe:
    _reject_digests(raw, where=source)
    recipe_id = raw.get("recipe_id")
    version = raw.get("version")
    if not isinstance(recipe_id, str) or not recipe_id.strip():
        raise ValidationError(
            "sil.recipe.missing_id",
            f"recipe_id required ({source})",
            field="recipe_id",
        )
    if not isinstance(version, str) or not version.strip():
        raise ValidationError(
            "sil.recipe.missing_version",
            f"version required ({source})",
            field="version",
        )
    required = _str_list(raw.get("required_capabilities", []), "required_capabilities", source)
    alias = raw.get("default_generate_alias", "genius")
    if not isinstance(alias, str) or not alias.strip():
        raise ValidationError(
            "sil.recipe.bad_alias",
            f"default_generate_alias required ({source})",
            field="default_generate_alias",
        )
    _assert_safe_alias(alias.strip())
    nodes_raw = raw.get("nodes")
    if not isinstance(nodes_raw, list) or not nodes_raw:
        raise ValidationError(
            "sil.recipe.missing_nodes",
            f"nodes must be a non-empty list ({source})",
            field="nodes",
        )
    nodes: list[DagNode] = []
    seen: set[str] = set()
    for i, item in enumerate(nodes_raw):
        if not isinstance(item, Mapping):
            raise ValidationError(
                "sil.recipe.invalid_node",
                f"nodes[{i}] must be an object ({source})",
                field="nodes",
            )
        node = _parse_node(item, source=f"{source}:nodes[{i}]")
        if node.node_id in seen:
            raise ValidationError(
                "sil.recipe.duplicate_node",
                f"duplicate node_id {node.node_id!r} ({source})",
                field="node_id",
            )
        seen.add(node.node_id)
        nodes.append(node)
    _validate_deps(nodes, source=source)
    return WorkflowRecipe(
        recipe_id=recipe_id.strip(),
        version=version.strip(),
        required_capabilities=tuple(required),
        default_generate_alias=alias.strip(),
        nodes=tuple(nodes),
    )


def _parse_node(raw: Mapping[str, Any], *, source: str) -> DagNode:
    _reject_digests(raw, where=source)
    node_id = raw.get("node_id")
    op = raw.get("op")
    if not isinstance(node_id, str) or not node_id.strip():
        raise ValidationError(
            "sil.recipe.invalid_node",
            f"node_id required ({source})",
            field="node_id",
        )
    if op not in NODE_OPS:
        raise ValidationError(
            "sil.recipe.invalid_op",
            f"unknown op {op!r} ({source})",
            field="op",
        )
    deps = _str_list(raw.get("deps", []), "deps", source)
    inputs = raw.get("inputs") or {}
    if not isinstance(inputs, dict):
        raise ValidationError(
            "sil.recipe.invalid_inputs",
            f"inputs must be an object ({source})",
            field="inputs",
        )
    _reject_digests(inputs, where=f"{source}.inputs")
    for v in inputs.values():
        if isinstance(v, str):
            _reject_digest_string(v, field="inputs")
    budget_raw = raw.get("budget") or {}
    if not isinstance(budget_raw, Mapping):
        raise ValidationError(
            "sil.recipe.invalid_budget",
            f"budget must be an object ({source})",
            field="budget",
        )
    budget = NodeBudget(
        max_tokens=_opt_nonneg_int(budget_raw.get("max_tokens"), "max_tokens", source),
        timeout_ms=_opt_nonneg_int(budget_raw.get("timeout_ms"), "timeout_ms", source),
        max_steps=_opt_nonneg_int(budget_raw.get("max_steps"), "max_steps", source),
    )
    degrade = raw.get("degrade_alternate")
    if degrade is not None and (not isinstance(degrade, str) or not degrade.strip()):
        raise ValidationError(
            "sil.recipe.invalid_degrade",
            f"degrade_alternate must be string or null ({source})",
            field="degrade_alternate",
        )
    key_tmpl = raw.get("idempotency_key_template")
    if not isinstance(key_tmpl, str) or not key_tmpl.strip():
        raise ValidationError(
            "sil.recipe.missing_idempotency",
            f"idempotency_key_template required ({source})",
            field="idempotency_key_template",
        )
    return DagNode(
        node_id=node_id.strip(),
        op=cast(NodeOp, op),
        deps=tuple(deps),
        inputs=dict(inputs),
        budget=budget,
        degrade_alternate=degrade.strip() if isinstance(degrade, str) else None,
        idempotency_key_template=key_tmpl.strip(),
    )


def _validate_deps(nodes: list[DagNode], *, source: str) -> None:
    ids = {n.node_id for n in nodes}
    for n in nodes:
        for d in n.deps:
            if d not in ids:
                raise ValidationError(
                    "sil.recipe.bad_dep",
                    f"node {n.node_id!r} deps unknown {d!r} ({source})",
                    field="deps",
                )
            if d == n.node_id:
                raise ValidationError(
                    "sil.recipe.dep_self",
                    f"node {n.node_id!r} cannot depend on self ({source})",
                    field="deps",
                )
    # Acyclic: Kahn
    indeg = {n.node_id: 0 for n in nodes}
    children: dict[str, list[str]] = {n.node_id: [] for n in nodes}
    for n in nodes:
        for d in n.deps:
            indeg[n.node_id] += 1
            children[d].append(n.node_id)
    queue = [i for i, deg in indeg.items() if deg == 0]
    seen = 0
    while queue:
        cur = queue.pop()
        seen += 1
        for ch in children[cur]:
            indeg[ch] -= 1
            if indeg[ch] == 0:
                queue.append(ch)
    if seen != len(nodes):
        raise ValidationError(
            "sil.recipe.cyclic",
            f"recipe node graph has a cycle ({source})",
            field="nodes",
        )


def _str_list(raw: object, field: str, source: str) -> list[str]:
    if not isinstance(raw, list):
        raise ValidationError(
            "sil.recipe.invalid_list",
            f"{field} must be a list ({source})",
            field=field,
        )
    out: list[str] = []
    for i, item in enumerate(raw):
        if not isinstance(item, str) or not item.strip():
            raise ValidationError(
                "sil.recipe.invalid_list",
                f"{field}[{i}] must be non-empty string ({source})",
                field=field,
            )
        _reject_digest_string(item, field=field)
        out.append(item.strip())
    return out


def _opt_nonneg_int(raw: object, field: str, source: str) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise ValidationError(
            "sil.recipe.invalid_budget",
            f"{field} must be non-negative int ({source})",
            field=field,
        )
    return raw


def _assert_safe_alias(alias: str) -> None:
    if "/" in alias or "\\" in alias or "digest" in alias.lower():
        raise ValidationError(
            "sil.routing.unsafe_alias",
            f"alias must not look like a path/digest: {alias!r}",
            field="alias",
        )
    if len(alias) > 64 or " " in alias:
        raise ValidationError(
            "sil.routing.unsafe_alias",
            f"alias invalid: {alias!r}",
            field="alias",
        )


def _reject_digests(payload: Mapping[str, Any], *, where: str) -> None:
    for key in payload:
        if "digest" in str(key).lower():
            raise ValidationError(
                "sil.intent.digest_forbidden",
                f"digest-related field {key!r} forbidden in {where}",
                field=str(key),
            )


def _reject_digest_string(value: str, *, field: str) -> None:
    if "digest" in value.lower():
        raise ValidationError(
            "sil.intent.digest_forbidden",
            "digest material forbidden in recipe strings",
            field=field,
        )
    # Reject bare sha256-looking literals.
    import re

    if re.fullmatch(r"[0-9a-fA-F]{64}", value.strip()):
        raise ValidationError(
            "sil.intent.digest_forbidden",
            "sha256 literal forbidden in recipes",
            field=field,
        )
