"""Control + re-exports for non-Spark handlers."""

from __future__ import annotations

from sil.dto.run import NodeResult
from sil.exec.handlers import HandlerContext
from sil.exec.handlers.context_assemble import handle_context_assemble
from sil.exec.handlers.gbrain_index_check import handle_gbrain_index_check
from sil.exec.handlers.gbrain_search import handle_gbrain_search
from sil.exec.handlers.memory_recall import handle_memory_recall
from sil.exec.handlers.memory_write import handle_memory_write
from sil.exec.handlers.product_ocr import handle_product_ocr
from sil.exec.handlers.respond_stream import handle_respond_stream
from sil.exec.handlers.tool_invoke import handle_tool_invoke

__all__ = [
    "handle_context_assemble",
    "handle_control_clarify",
    "handle_control_fail",
    "handle_gbrain_index_check",
    "handle_gbrain_search",
    "handle_memory_recall",
    "handle_memory_write",
    "handle_product_ocr",
    "handle_respond_stream",
    "handle_tool_invoke",
]


def handle_control_clarify(ctx: HandlerContext) -> NodeResult:
    ctx.state.status = "clarifying"
    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={"clarify": True},
        error=None,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )


def handle_control_fail(ctx: HandlerContext) -> NodeResult:
    msg = str(ctx.node.inputs.get("message") or "control.fail")
    return NodeResult(
        node_id=ctx.node.node_id,
        status="failed",
        output={},
        error=msg,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )
