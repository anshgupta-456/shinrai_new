"""gbrain.index_check handler (P4-M10)."""

from __future__ import annotations

from sil.dto.run import NodeResult
from sil.exec.handlers import HandlerContext


def handle_gbrain_index_check(ctx: HandlerContext) -> NodeResult:
    raw = ctx.node.inputs.get("doc_ids") or []
    doc_ids = [str(x) for x in raw] if isinstance(raw, list) else []
    present = ctx.retrieval.index_check(doc_ids)
    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={"present": present},
        error=None,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )
