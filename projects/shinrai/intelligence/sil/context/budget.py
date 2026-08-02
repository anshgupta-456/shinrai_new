"""Token budget + drop-order policy (design §9.2)."""

from __future__ import annotations

import os
from dataclasses import replace

from sil.dto.context import (
    ContextParts,
    ContextPolicy,
    ConversationTurn,
    EvidenceBlock,
    TokenBudget,
)


def default_token_budget() -> int:
    return int(os.environ.get("SIL_CONTEXT_TOKEN_BUDGET_DEFAULT", "4096"))


def summary_tail_turns() -> int:
    return int(os.environ.get("SIL_CONTEXT_SUMMARY_TAIL_TURNS", "6"))


def estimate_tokens(text: str) -> int:
    """
    Approximate token count without a model tokenizer.
    CJK-heavy text ≈ 1 token / char; otherwise ≈ chars/4.
    """
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u3040" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf")
    if cjk * 2 >= len(text):
        return max(1, len(text))
    return max(1, (len(text) + 3) // 4)


def estimate_parts_tokens(parts: ContextParts, *, policy_fence: str) -> int:
    total = 0
    total += estimate_tokens(parts.persona)
    total += estimate_tokens(policy_fence)
    total += estimate_tokens(parts.extra_fences)
    total += estimate_tokens(parts.workspace_memory)
    total += estimate_tokens(parts.rolling_summary)
    for turn in parts.conversation_window:
        total += estimate_tokens(f"{turn.role}: {turn.text}")
    for ev in parts.evidence:
        total += estimate_tokens(f"[{ev.index}] {ev.text}")
    for tr in parts.tool_results:
        total += estimate_tokens(tr.text)
    total += estimate_tokens(parts.user_turn)
    return total


def apply_drop_order(
    parts: ContextParts,
    budget: TokenBudget,
    policy: ContextPolicy,
    *,
    policy_fence: str,
) -> tuple[ContextParts, list[str]]:
    """
    Drop until under budget. Order (design §9.2):
      1. oldest conversation turns
      2. lowest-score evidence chunks (never citation anchors if citation_required)
      3. workspace memory fluff
    Returns rebuilt parts + truncation flags. Single rebuild path (loop until fit).
    """
    flags: list[str] = []
    current = parts

    if estimate_parts_tokens(current, policy_fence=policy_fence) <= budget.max_tokens:
        return current, flags

    # 1) Drop oldest conversation turns first.
    turns = list(current.conversation_window)
    turns_sorted = sorted(turns, key=lambda t: t.turn_index)
    while (
        turns_sorted
        and estimate_parts_tokens(
            replace(current, conversation_window=tuple(turns_sorted)),
            policy_fence=policy_fence,
        )
        > budget.max_tokens
    ):
        dropped = turns_sorted.pop(0)
        flags.append(f"drop_conversation:{dropped.turn_index}")
        current = replace(current, conversation_window=tuple(turns_sorted))

    if estimate_parts_tokens(current, policy_fence=policy_fence) <= budget.max_tokens:
        return current, flags

    # 2) Drop low-score evidence; retain citation anchors when required.
    evidence = list(current.evidence)
    droppable = sorted(
        [e for e in evidence if not (policy.citation_required and e.citation_anchor)],
        key=lambda e: (e.score, e.index),
    )
    kept = {e.index: e for e in evidence}
    for ev in droppable:
        if estimate_parts_tokens(current, policy_fence=policy_fence) <= budget.max_tokens:
            break
        if ev.index in kept:
            del kept[ev.index]
            flags.append(f"drop_evidence:{ev.index}")
            current = replace(
                current,
                evidence=tuple(sorted(kept.values(), key=lambda e: e.index)),
            )

    if estimate_parts_tokens(current, policy_fence=policy_fence) <= budget.max_tokens:
        return current, flags

    # 3) Memory fluff — truncate workspace memory (keep short head).
    if current.workspace_memory.strip():
        mem = current.workspace_memory.strip()
        # Progressive trim by half until fits or tiny.
        while (
            len(mem) > 64
            and estimate_parts_tokens(
                replace(current, workspace_memory=mem),
                policy_fence=policy_fence,
            )
            > budget.max_tokens
        ):
            mem = mem[: max(64, len(mem) // 2)].rstrip()
            flags.append("drop_memory_fluff")
        current = replace(current, workspace_memory=mem)
        if (
            estimate_parts_tokens(current, policy_fence=policy_fence) > budget.max_tokens
            and not (policy.citation_required and current.evidence)
        ):
            # Last resort: clear non-anchor memory entirely.
            current = replace(current, workspace_memory="")
            flags.append("drop_memory_all")

    # Still over: drop rolling summary (not citation).
    if (
        estimate_parts_tokens(current, policy_fence=policy_fence) > budget.max_tokens
        and current.rolling_summary
    ):
        current = replace(current, rolling_summary="")
        flags.append("drop_rolling_summary")

    # Overflow with only protected citation anchors + user turn left:
    # do NOT drop anchors; flag overflow for honesty.
    if estimate_parts_tokens(current, policy_fence=policy_fence) > budget.max_tokens:
        flags.append("overflow_retained_citations")

    return current, flags


def retain_citation_anchors(
    evidence: tuple[EvidenceBlock, ...],
    *,
    citation_required: bool,
) -> tuple[EvidenceBlock, ...]:
    """Filter helper: when citation_required, only anchors are mandatory keepers."""
    if not citation_required:
        return evidence
    return tuple(e for e in evidence if e.citation_anchor) or evidence


def conversation_tail(
    turns: tuple[ConversationTurn, ...],
    *,
    tail: int | None = None,
) -> tuple[ConversationTurn, ...]:
    n = summary_tail_turns() if tail is None else tail
    if n <= 0 or len(turns) <= n:
        return turns
    ordered = sorted(turns, key=lambda t: t.turn_index)
    return tuple(ordered[-n:])
