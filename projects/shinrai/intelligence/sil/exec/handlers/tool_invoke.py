"""tool.invoke DAG handler (P4-M7)."""

from __future__ import annotations

from typing import Any

from sil.dto.run import NodeResult
from sil.dto.tools import ToolSession
from sil.errors import ValidationError
from sil.exec.handlers import HandlerContext
from sil.tools.router import calls_from_node_inputs, default_tool_port


def handle_tool_invoke(ctx: HandlerContext) -> NodeResult:
    """
    Dispatch read/mint tools via ToolPort.
    Mint → approval_draft meta only (draft_id). Never land/send.
    """
    tools = ctx.tools or default_tool_port()
    router = tools

    inputs = ctx.node.inputs
    raw_allow = inputs.get("allowlist") or inputs.get("tool_allowlist") or ctx.dag.tool_allowlist
    if isinstance(raw_allow, (list, tuple)):
        allowlist = tuple(str(x) for x in raw_allow)
    else:
        allowlist = tuple(ctx.dag.tool_allowlist)

    session = ToolSession(
        tenant_id=ctx.state.tenant_id,
        product=ctx.state.product,
        user_id=str(ctx.state.user_id or ""),
        run_id=ctx.run_id,
    )
    if not session.user_id:
        return NodeResult(
            node_id=ctx.node.node_id,
            status="failed",
            output={"mint_only": True},
            error="sil.tools.unbound_user",
            attempts=1,
            idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
        )

    calls = calls_from_node_inputs(dict(inputs))
    # Upstream generate may stash tool_calls
    if not calls:
        for dep in ctx.node.deps:
            prev = ctx.node_outputs.get(dep) or {}
            upstream = prev.get("tool_calls")
            if isinstance(upstream, list):
                calls = calls_from_node_inputs({"calls": upstream})
                break

    results: list[dict[str, Any]] = []
    drafts: list[dict[str, str]] = []
    fenced: list[str] = []

    if not calls:
        # No-op complete — allow empty tool step in recipes.
        return NodeResult(
            node_id=ctx.node.node_id,
            status="completed",
            output={
                "tool_results": [],
                "allowlist": list(allowlist),
                "mint_only": True,
                "approval_drafts": [],
            },
            error=None,
            attempts=1,
            idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
        )

    for call in calls:
        try:
            result = router.invoke(call, session=session, allowlist=allowlist)
        except ValidationError as exc:
            return NodeResult(
                node_id=ctx.node.node_id,
                status="failed",
                output={"mint_only": True, "allowlist": list(allowlist)},
                error=f"{exc.code}:{exc.message}",
                attempts=1,
                idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
            )
        fenced.append(result.fenced_payload)
        entry: dict[str, Any] = {
            "ok": result.ok,
            "tool": call.name,
            "tool_class": result.tool_class or call.tool_class,
            "fenced": result.fenced_payload,
            "error": result.error,
            "error_code": result.error_code,
        }
        if result.draft is not None:
            draft_frame = {
                "draft_id": result.draft.draft_id,
                "action_kind": result.draft.action_kind,
                "tool_name": result.draft.tool_name,
            }
            drafts.append(draft_frame)
            entry["approval_draft"] = draft_frame
            ctx.store.append_event(
                ctx.run_id,
                {"type": "approval_draft", **draft_frame},
            )
        results.append(entry)
        if not result.ok:
            # Feed error once; do not auto-retry (executor mint policy).
            return NodeResult(
                node_id=ctx.node.node_id,
                status="failed",
                output={
                    "tool_results": results,
                    "allowlist": list(allowlist),
                    "mint_only": True,
                    "approval_drafts": drafts,
                    "fenced_payloads": fenced,
                },
                error=result.error_code or result.error or "tool_failed",
                attempts=1,
                idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
            )

    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={
            "tool_results": results,
            "allowlist": list(allowlist),
            "mint_only": True,
            "approval_drafts": drafts,
            "fenced_payloads": fenced,
            "text": "\n".join(fenced),
        },
        error=None,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )
