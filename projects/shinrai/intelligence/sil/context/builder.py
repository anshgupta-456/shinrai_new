"""Context window assembly (design §9.1)."""

from __future__ import annotations

from typing import Any

from sil.context.budget import (
    apply_drop_order,
    conversation_tail,
    default_token_budget,
    estimate_parts_tokens,
    estimate_tokens,
)
from sil.context.fences import fence_untrusted, policy_fence_block
from sil.context.language import (
    localize_layer_headers,
    persona_language_instruction,
    resolve_chat_locale,
)
from sil.dto.context import (
    AssembledContext,
    ContextParts,
    ContextPolicy,
    EvidenceBlock,
    TokenBudget,
    ToolResultBlock,
)


def assemble_context(
    parts: ContextParts,
    budget: TokenBudget | None = None,
    policy: ContextPolicy | None = None,
) -> AssembledContext:
    """
    Pure assembler: language → fences → one drop/rebuild path → layer order.
    Never silently drops citation anchors when citation_required.
    """
    tok_budget = budget or TokenBudget(max_tokens=default_token_budget())
    locale = resolve_chat_locale(
        ui_locale=(policy.locale if policy else "en"),
        user_turn=parts.user_turn,
    )
    ctx_policy = policy or ContextPolicy(
        citation_required=False,
        locale=locale,
        product="corporate",
    )
    # Prefer resolved chat locale over stale policy locale when they differ.
    ctx_policy = ContextPolicy(
        citation_required=ctx_policy.citation_required,
        locale=locale,
        product=ctx_policy.product,
    )

    policy_fence = policy_fence_block(product=ctx_policy.product, locale=locale)
    if parts.extra_fences.strip():
        policy_fence = policy_fence + "\n" + parts.extra_fences.strip()

    # Fence tool results up-front (UNTRUSTED).
    fenced_tools = tuple(
        ToolResultBlock(
            text=fence_untrusted(tr.text, source=tr.source),
            source=tr.source,
        )
        for tr in parts.tool_results
        if tr.text.strip()
    )

    # Conversation: keep summary + tail when long.
    turns = conversation_tail(parts.conversation_window)
    working = ContextParts(
        persona=_with_language_instruction(parts.persona, locale),
        workspace_memory=parts.workspace_memory,
        conversation_window=turns,
        evidence=parts.evidence,
        tool_results=fenced_tools,
        user_turn=parts.user_turn,
        rolling_summary=parts.rolling_summary,
        extra_fences="",
    )

    trimmed, flags = apply_drop_order(
        working,
        tok_budget,
        ctx_policy,
        policy_fence=policy_fence,
    )

    text, messages, citation_map, sidecar = _render_layers(
        trimmed, policy_fence=policy_fence, locale=locale
    )
    notes: list[str] = [f"locale:{locale}"]
    if flags:
        notes.append("truncated")

    return AssembledContext(
        text=text,
        messages=messages,
        citation_map=citation_map,
        truncated_flags=tuple(flags),
        token_estimate=estimate_tokens(text),
        locale=locale,
        policy_notes=tuple(notes),
        citation_sidecar=sidecar,
    )


def _with_language_instruction(persona: str, locale: str) -> str:
    instr = persona_language_instruction(locale)  # type: ignore[arg-type]
    base = persona.strip()
    if not base:
        return instr
    if instr in base:
        return base
    return f"{base}\n{instr}"


def _render_layers(
    parts: ContextParts,
    *,
    policy_fence: str,
    locale: str,
) -> tuple[str, tuple[dict[str, str], ...], dict[int, EvidenceBlock], dict[int, dict[str, Any]]]:
    headers = localize_layer_headers(locale)  # type: ignore[arg-type]
    sections: list[str] = []

    # 1. System / persona
    if parts.persona.strip():
        sections.append(f"{headers['persona']}\n{parts.persona.strip()}")

    # 2. Policy fences
    sections.append(f"{headers['policy']}\n{policy_fence.strip()}")

    # 3. Workspace memory
    if parts.workspace_memory.strip():
        sections.append(f"{headers['workspace']}\n{parts.workspace_memory.strip()}")

    # 4. Conversation (summary + window)
    if parts.rolling_summary.strip():
        sections.append(f"{headers['summary']}\n{parts.rolling_summary.strip()}")
    if parts.conversation_window:
        ordered = sorted(parts.conversation_window, key=lambda x: x.turn_index)
        lines = [f"{t.role}: {t.text}" for t in ordered]
        sections.append(f"{headers['conversation']}\n" + "\n".join(lines))

    # 5. Evidence with [n] + sidecar
    citation_map: dict[int, EvidenceBlock] = {}
    sidecar: dict[int, dict[str, Any]] = {}
    if parts.evidence:
        ev_lines: list[str] = []
        for ev in sorted(parts.evidence, key=lambda e: e.index):
            citation_map[ev.index] = ev
            sidecar[ev.index] = {
                "page": ev.page,
                "bbox": ev.bbox,
                "char_start": ev.char_start,
                "char_end": ev.char_end,
                "doc_id": ev.doc_id,
                "score": ev.score,
                "citation_anchor": ev.citation_anchor,
            }
            # Evidence body is untrusted retrieved text — fence it.
            body = fence_untrusted(ev.text, source=f"evidence[{ev.index}]")
            ev_lines.append(f"[{ev.index}]\n{body}")
        sections.append(f"{headers['evidence']}\n" + "\n".join(ev_lines))

    # 6. Tool results (already fenced)
    if parts.tool_results:
        tool_body = "\n".join(tr.text for tr in parts.tool_results if tr.text)
        sections.append(f"{headers['tools']}\n{tool_body}")

    # 7. User turn
    sections.append(f"{headers['user']}\n{parts.user_turn.strip()}")

    text = "\n\n".join(sections)
    messages: tuple[dict[str, str], ...] = (
        {"role": "system", "content": "\n\n".join(sections[:-1])},
        {"role": "user", "content": parts.user_turn.strip()},
    )
    return text, messages, citation_map, sidecar


# Re-export estimate for handlers/tests
__all__ = ["assemble_context", "estimate_parts_tokens", "estimate_tokens"]
