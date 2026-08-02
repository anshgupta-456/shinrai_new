"""memory.write DAG handler — explicit writes only (P4-M8)."""

from __future__ import annotations

from sil.dto.memory import ConversationTurn, MemoryFact, MemoryNamespace
from sil.dto.run import NodeResult
from sil.errors import ValidationError
from sil.exec.handlers import HandlerContext
from sil.memory import default_memory_port


def handle_memory_write(ctx: HandlerContext) -> NodeResult:
    """
    Explicit memory write node. Generate handlers must NOT call this implicitly.
    """
    memory = ctx.memory or default_memory_port()
    inputs = ctx.node.inputs
    ns = MemoryNamespace(
        tenant_id=ctx.state.tenant_id,
        product=ctx.state.product,
        user_id=ctx.state.user_id,
        conversation_id=str(inputs.get("conversation_id") or ""),
    )
    lane = str(inputs.get("lane") or "workspace")
    written: list[str] = []

    try:
        if lane == "conversation":
            role = str(inputs.get("role") or "user")
            text = str(inputs.get("text") or inputs.get("message") or "")
            if not text.strip():
                raise ValidationError(
                    "sil.memory.empty_turn",
                    "conversation write requires text",
                    field="text",
                )
            turn = ConversationTurn(
                role=role,
                text=text,
                turn_index=int(inputs.get("turn_index") or 0),
            )
            memory.write_conversation_turn(ns, turn)
            if bool(inputs.get("summarize", True)):
                memory.maybe_summarize(ns)
            written.append("conversation")
        elif lane == "workspace":
            key = str(inputs.get("key") or "")
            value = str(inputs.get("value") or "")
            if not key or not value:
                raise ValidationError(
                    "sil.memory.empty_fact",
                    "workspace write requires key and value",
                    field="key",
                )
            fact = MemoryFact(
                key=key,
                value=value,
                tenant_id=ns.tenant_id,
                product=ns.product,
                lane="workspace",
            )
            memory.write_workspace_fact(ns, fact)
            written.append("workspace")
        elif lane == "semantic":
            key = str(inputs.get("key") or "")
            value = str(inputs.get("value") or "")
            if not key or not value:
                raise ValidationError(
                    "sil.memory.empty_fact",
                    "semantic write requires key and value",
                    field="key",
                )
            fact = MemoryFact(
                key=key,
                value=value,
                tenant_id=ns.tenant_id,
                product=ns.product,
                lane="semantic",
            )
            memory.write_semantic_fact(ns, fact)
            written.append("semantic")
        else:
            raise ValidationError(
                "sil.memory.bad_lane",
                f"unknown memory lane: {lane!r}",
                field="lane",
            )
    except ValidationError as exc:
        return NodeResult(
            node_id=ctx.node.node_id,
            status="failed",
            output={"written": False},
            error=f"{exc.code}:{exc.message}",
            attempts=1,
            idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
        )
    except Exception as exc:
        # Fail soft: continue flag (design §15) — mark degraded, do not crash run
        # unless node is hard-required. Handler returns completed with written=False.
        flag = "memory_write_down"
        if flag not in ctx.state.degraded_flags:
            ctx.state.degraded_flags.append(flag)
            ctx.store.append_event(ctx.run_id, {"type": "degraded", "reason": flag})
        return NodeResult(
            node_id=ctx.node.node_id,
            status="completed",
            output={"written": False, "degraded": True, "error": str(exc)},
            error=None,
            attempts=1,
            idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
        )

    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={"written": True, "lanes": written, "lane": lane},
        error=None,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )
