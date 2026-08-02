"""context.assemble handler — uses pure Context Builder (P4-M6)."""

from __future__ import annotations

from typing import Any

from sil.context import assemble_context
from sil.dto.context import (
    ContextParts,
    ContextPolicy,
    ConversationTurn,
    EvidenceBlock,
    TokenBudget,
    ToolResultBlock,
)
from sil.dto.run import NodeResult
from sil.exec.handlers import HandlerContext


def handle_context_assemble(ctx: HandlerContext) -> NodeResult:
    inputs = ctx.node.inputs
    locale_raw = str(inputs.get("locale") or "en")
    locale = "ja" if locale_raw.lower().startswith("ja") else "en"
    product = str(inputs.get("product") or ctx.state.product or "corporate")
    citation_required = bool(inputs.get("citation_required", False))

    user_turn = str(inputs.get("message") or inputs.get("user_turn") or "")
    if not user_turn:
        for dep in ctx.node.deps:
            prev = ctx.node_outputs.get(dep) or {}
            if isinstance(prev.get("text"), str) and prev["text"]:
                user_turn = str(prev["text"])
                break

    evidence = _evidence_from_inputs(inputs, ctx)
    tool_results = _tools_from_inputs(inputs, ctx)
    conversation = _conversation_from_inputs(inputs)
    persona = str(inputs.get("persona") or "")
    workspace = str(inputs.get("workspace_memory") or "")
    summary = str(inputs.get("rolling_summary") or "")

    max_tokens = inputs.get("max_tokens")
    if max_tokens is None and ctx.node.budget.max_tokens is not None:
        max_tokens = ctx.node.budget.max_tokens
    budget = TokenBudget(max_tokens=int(max_tokens or 4096))

    parts = ContextParts(
        persona=persona,
        workspace_memory=workspace,
        conversation_window=conversation,
        evidence=evidence,
        tool_results=tool_results,
        user_turn=user_turn,
        rolling_summary=summary,
    )
    policy = ContextPolicy(
        citation_required=citation_required,
        locale=locale,  # type: ignore[arg-type]
        product=product,
    )
    assembled = assemble_context(parts, budget, policy)

    return NodeResult(
        node_id=ctx.node.node_id,
        status="completed",
        output={
            "text": assembled.text,
            "prompt": assembled.text,
            "locale": assembled.locale,
            "mode": inputs.get("mode"),
            "doc_ids": inputs.get("doc_ids") or [],
            "citation_map": {
                str(k): {
                    "text": v.text,
                    "score": v.score,
                    "page": v.page,
                    "doc_id": v.doc_id,
                }
                for k, v in assembled.citation_map.items()
            },
            "citation_sidecar": {
                str(k): v for k, v in assembled.citation_sidecar.items()
            },
            "truncated_flags": list(assembled.truncated_flags),
            "token_estimate": assembled.token_estimate,
        },
        error=None,
        attempts=1,
        idempotency_key=ctx.node.idempotency_key_template.format(run_id=ctx.run_id),
    )


def _evidence_from_inputs(
    inputs: dict[str, Any], ctx: HandlerContext
) -> tuple[EvidenceBlock, ...]:
    raw = inputs.get("evidence")
    blocks: list[EvidenceBlock] = []
    if isinstance(raw, list):
        for i, item in enumerate(raw):
            if isinstance(item, dict):
                blocks.append(
                    EvidenceBlock(
                        index=int(item.get("index", i + 1)),
                        text=str(item.get("text") or ""),
                        score=float(item.get("score") or 0.0),
                        page=item.get("page") if isinstance(item.get("page"), int) else None,
                        doc_id=str(item["doc_id"]) if item.get("doc_id") else None,
                        citation_anchor=bool(item.get("citation_anchor", True)),
                    )
                )
    # Upstream search/rerank chunks
    if not blocks:
        for dep in ctx.node.deps:
            prev = ctx.node_outputs.get(dep) or {}
            chunks = prev.get("chunks") or prev.get("results")
            if not isinstance(chunks, list):
                continue
            for i, c in enumerate(chunks):
                if isinstance(c, dict):
                    blocks.append(
                        EvidenceBlock(
                            index=int(c.get("index", i + 1)),
                            text=str(c.get("text") or c.get("content") or ""),
                            score=float(c.get("score") or c.get("relevance_score") or 0.0),
                            page=c.get("page") if isinstance(c.get("page"), int) else None,
                            doc_id=str(c["doc_id"]) if c.get("doc_id") else None,
                            citation_anchor=True,
                        )
                    )
                else:
                    blocks.append(
                        EvidenceBlock(index=i + 1, text=str(c), score=0.0, citation_anchor=True)
                    )
            break
    return tuple(blocks)


def _tools_from_inputs(
    inputs: dict[str, Any], ctx: HandlerContext
) -> tuple[ToolResultBlock, ...]:
    raw = inputs.get("tool_results")
    out: list[ToolResultBlock] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                out.append(
                    ToolResultBlock(
                        text=str(item.get("text") or item.get("content") or ""),
                        source=str(item.get("source") or "tool"),
                    )
                )
            else:
                out.append(ToolResultBlock(text=str(item), source="tool"))
    for dep in ctx.node.deps:
        prev = ctx.node_outputs.get(dep) or {}
        if prev.get("mint_only") and isinstance(prev.get("tool_results"), list):
            for item in prev["tool_results"]:
                out.append(ToolResultBlock(text=str(item), source="tool"))
    return tuple(out)


def _conversation_from_inputs(inputs: dict[str, Any]) -> tuple[ConversationTurn, ...]:
    raw = inputs.get("conversation") or inputs.get("conversation_window")
    if not isinstance(raw, list):
        return ()
    turns: list[ConversationTurn] = []
    for i, item in enumerate(raw):
        if isinstance(item, dict):
            turns.append(
                ConversationTurn(
                    turn_index=int(item.get("turn_index", i)),
                    role=str(item.get("role") or "user"),
                    text=str(item.get("text") or item.get("content") or ""),
                )
            )
    return tuple(turns)
