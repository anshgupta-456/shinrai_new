"""gbrain.search handler (P4-M10)."""

from __future__ import annotations

from typing import Any

from sil.dto.run import NodeResult
from sil.exec.handlers import HandlerContext
from sil.observability.metrics import get_metrics


def handle_gbrain_search(ctx: HandlerContext) -> NodeResult:
    query = str(ctx.node.inputs.get("message") or ctx.node.inputs.get("query") or "")
    if not query:
        for dep in ctx.node.deps:
            prev = ctx.node_outputs.get(dep) or {}
            if isinstance(prev.get("text"), str) and prev["text"]:
                query = str(prev["text"])
                break
            if isinstance(prev.get("message"), str) and prev["message"]:
                query = str(prev["message"])
                break
    doc_ids = ctx.node.inputs.get("doc_ids")
    ids = [str(x) for x in doc_ids] if isinstance(doc_ids, list) else None
    chunks = ctx.retrieval.search(query, doc_ids=ids)

    degraded: list[str] = []
    adapter = ctx.retrieval
    last = getattr(adapter, "last_degraded", None)
    if isinstance(last, list):
        degraded.extend(str(x) for x in last)
    if getattr(adapter, "lexical_only", False):
        flag = "lexical_only"
        if flag not in ctx.state.degraded_flags:
            ctx.state.degraded_flags.append(flag)
            ctx.store.append_event(ctx.run_id, {"type": "degraded", "reason": flag})
            get_metrics().inc_degraded(reason=flag)

    citation_map: dict[str, Any] = {}
    citation_sidecar: dict[str, Any] = {}
    for i, chunk in enumerate(chunks, start=1):
        citation_map[str(i)] = {
            "text": str(chunk.get("text") or ""),
            "doc_id": str(chunk.get("doc_id") or ""),
        }
        side: dict[str, Any] = {}
        if chunk.get("page") is not None:
            side["page"] = chunk["page"]
        if chunk.get("bbox") is not None:
            side["bbox"] = chunk["bbox"]
        if side:
            citation_sidecar[str(i)] = side

    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={
            "chunks": chunks,
            "query": query,
            "citation_map": citation_map,
            "citation_sidecar": citation_sidecar,
            "degraded": degraded,
        },
        error=None,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )
