"""memory.recall DAG handler (P4-M8)."""

from __future__ import annotations

from typing import Any

from sil.dto.memory import MemoryNamespace
from sil.dto.run import NodeResult
from sil.exec.handlers import HandlerContext
from sil.memory import MemoryService, default_memory_port


def handle_memory_recall(ctx: HandlerContext) -> NodeResult:
    memory = ctx.memory or default_memory_port()
    inputs = ctx.node.inputs
    ns = MemoryNamespace(
        tenant_id=ctx.state.tenant_id,
        product=ctx.state.product,
        user_id=ctx.state.user_id,
        conversation_id=str(inputs.get("conversation_id") or ""),
    )
    query = str(inputs.get("query") or inputs.get("message") or "")
    raw_lanes = inputs.get("lanes") or ("conversation", "workspace", "semantic")
    if isinstance(raw_lanes, (list, tuple)):
        lanes = tuple(str(x) for x in raw_lanes)
    else:
        lanes = ("conversation", "workspace", "semantic")

    # Explicit summarize check on recall when requested
    if bool(inputs.get("summarize", False)) and isinstance(memory, MemoryService):
        memory.maybe_summarize(ns)

    if isinstance(memory, MemoryService):
        result = memory.recall_all(ns, query=query, lanes=lanes)
    else:
        # Duck-typed MemoryPort
        blocks: list[Any] = []
        flags: list[str] = []
        conv = None
        if "conversation" in lanes:
            conv = memory.recall_conversation(ns)
        if "workspace" in lanes:
            ws = memory.recall_workspace(ns)
            blocks.extend(list(ws.blocks))
            flags.extend(list(ws.degraded_flags))
        if "semantic" in lanes:
            sem = memory.recall_semantic(ns, query=query)
            blocks.extend(list(sem.blocks))
            flags.extend(list(sem.degraded_flags))
        from sil.dto.memory import MemoryBlock, MemoryRecallResult

        typed_blocks = tuple(b for b in blocks if isinstance(b, MemoryBlock))
        result = MemoryRecallResult(
            blocks=typed_blocks,
            conversation=conv,
            degraded_flags=tuple(flags),
            ok=True,
        )

    for flag in result.degraded_flags:
        if flag not in ctx.state.degraded_flags:
            ctx.state.degraded_flags.append(flag)
            ctx.store.append_event(ctx.run_id, {"type": "degraded", "reason": flag})

    workspace_text = "\n".join(
        b.text for b in result.blocks if b.lane == "workspace"
    )
    text = "\n".join(b.text for b in result.blocks)

    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={
            "blocks": [
                {
                    "lane": b.lane,
                    "text": b.text,
                    "source_key": b.source_key,
                    "score": b.score,
                }
                for b in result.blocks
            ],
            "text": text,
            "workspace_memory": workspace_text,
            "rolling_summary": (
                result.conversation.summary if result.conversation else ""
            ),
            "degraded_flags": list(result.degraded_flags),
            "lanes": list(lanes),
            # Honest: this is memory lane, not doc RAG
            "lane_kind": "memory",
            "not_doc_rag": True,
        },
        error=None,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )
