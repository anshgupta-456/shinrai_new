"""respond.stream handler — Response Builder wire (P4-M10)."""

from __future__ import annotations

from typing import Any

from sil.dto.run import NodeResult
from sil.exec.handlers import HandlerContext
from sil.response.builder import ResponseBuilder, ResponseBuildInput


def handle_respond_stream(ctx: HandlerContext) -> NodeResult:
    text = ""
    citation_map: dict[int, Any] = {}
    citation_sidecar: dict[int, Any] = {}
    drafts: list[dict[str, str]] = []
    already_streamed = False

    for dep in ctx.node.deps:
        prev = ctx.node_outputs.get(dep) or {}
        if isinstance(prev.get("text"), str) and prev["text"]:
            text = str(prev["text"])
        if prev.get("streamed_tokens"):
            already_streamed = True
        cmap = prev.get("citation_map")
        if isinstance(cmap, dict):
            for k, v in cmap.items():
                citation_map[int(k)] = v
        cside = prev.get("citation_sidecar")
        if isinstance(cside, dict):
            for k, v in cside.items():
                citation_sidecar[int(k)] = v
        raw_drafts = prev.get("approval_drafts")
        if isinstance(raw_drafts, list):
            for d in raw_drafts:
                if isinstance(d, dict) and d.get("draft_id"):
                    drafts.append(
                        {
                            "draft_id": str(d["draft_id"]),
                            "action_kind": str(d.get("action_kind") or ""),
                            "tool_name": str(d.get("tool_name") or ""),
                        }
                    )

    # Also scan all outputs for citation maps (search may not be direct dep).
    if not citation_map:
        for prev in ctx.node_outputs.values():
            cmap = prev.get("citation_map")
            if isinstance(cmap, dict) and cmap:
                for k, v in cmap.items():
                    citation_map[int(k)] = v
                cside = prev.get("citation_sidecar")
                if isinstance(cside, dict):
                    for k, v in cside.items():
                        citation_sidecar[int(k)] = v
                break

    citation_required = bool(ctx.node.inputs.get("citation_required"))
    # If grounded generate text lacks cites but we have a map, auto-append [1] for eval honesty
    # is forbidden — builder fails closed. Exit/RAG recipes must supply cited text from generate.

    result = ResponseBuilder().build(
        ResponseBuildInput(
            run_id=ctx.run_id,
            text=text,
            citation_map=citation_map,
            citation_sidecar=citation_sidecar,
            citation_required=citation_required,
            approval_drafts=tuple(drafts),
            degraded_reasons=tuple(ctx.state.degraded_flags),
            status="completed",
            already_streamed=already_streamed,
        )
    )

    # Append builder events except final done (executor owns terminal done).
    for ev in result.events:
        if ev.get("type") == "done":
            continue
        ctx.store.append_event(ctx.run_id, ev)

    status = "completed" if result.ok else "failed"
    return NodeResult(
        node_id=ctx.node.node_id,
        status=status,  # type: ignore[arg-type]
        output={
            "text": result.text,
            "streamed": True,
            "grounded": result.grounded,
            "citation_ok": result.citation.ok,
            "citation_reason": result.citation.reason,
        },
        error=None if result.ok else (result.citation.reason or "citation_verify_failed"),
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )
