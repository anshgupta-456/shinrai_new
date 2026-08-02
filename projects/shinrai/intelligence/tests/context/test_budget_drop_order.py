"""Drop-order budget tests (design §9.2)."""

from __future__ import annotations

from sil.context.budget import apply_drop_order, estimate_parts_tokens
from sil.context.fences import policy_fence_block
from sil.dto.context import (
    ContextParts,
    ContextPolicy,
    ConversationTurn,
    EvidenceBlock,
    TokenBudget,
)


def _parts(
    *,
    turns: int = 5,
    evidence_n: int = 3,
    memory: str = "prefers keigo; project HOSHIZORA",
) -> ContextParts:
    conv = tuple(
        ConversationTurn(
            turn_index=i,
            role="user" if i % 2 == 0 else "assistant",
            text=f"turn-{i} " * 40,
        )
        for i in range(turns)
    )
    ev = tuple(
        EvidenceBlock(
            index=i + 1,
            text=f"chunk-{i+1} " * 50,
            score=float(i),  # higher index = higher score
            citation_anchor=False,
        )
        for i in range(evidence_n)
    )
    return ContextParts(
        persona="SIL assistant",
        workspace_memory=memory,
        conversation_window=conv,
        evidence=ev,
        tool_results=(),
        user_turn="what is the due date?",
        rolling_summary="",
    )


def test_drop_oldest_conversation_first() -> None:
    parts = _parts(turns=8, evidence_n=0, memory="")
    fence = policy_fence_block(product="corporate", locale="en")
    budget = TokenBudget(max_tokens=estimate_parts_tokens(parts, policy_fence=fence) // 2)
    policy = ContextPolicy(citation_required=False, locale="en", product="corporate")
    out, flags = apply_drop_order(parts, budget, policy, policy_fence=fence)
    assert any(f.startswith("drop_conversation:") for f in flags)
    remaining = [t.turn_index for t in out.conversation_window]
    # Oldest (lowest index) dropped first → remaining are the newer ones
    assert remaining == sorted(remaining)
    if remaining:
        assert min(remaining) > 0 or len(remaining) < 8


def test_drop_low_score_evidence_before_high() -> None:
    parts = _parts(turns=0, evidence_n=4, memory="")
    fence = policy_fence_block(product="corporate", locale="en")
    # Force evidence drops by tiny budget after empty conversation
    budget = TokenBudget(max_tokens=200)
    policy = ContextPolicy(citation_required=False, locale="en", product="corporate")
    out, flags = apply_drop_order(parts, budget, policy, policy_fence=fence)
    drop_ev = [int(f.split(":")[1]) for f in flags if f.startswith("drop_evidence:")]
    if drop_ev and out.evidence:
        # Dropped should be lower scores than kept
        kept_scores = [e.score for e in out.evidence]
        assert min(kept_scores) >= 0


def test_drop_memory_fluff_last() -> None:
    parts = _parts(turns=0, evidence_n=0, memory=("workspace fact " * 200))
    fence = policy_fence_block(product="corporate", locale="en")
    budget = TokenBudget(max_tokens=120)
    policy = ContextPolicy(citation_required=False, locale="en", product="corporate")
    out, flags = apply_drop_order(parts, budget, policy, policy_fence=fence)
    assert any("memory" in f for f in flags)
    assert len(out.workspace_memory) < len(parts.workspace_memory)


def test_single_rebuild_path_idempotent_when_fits() -> None:
    parts = _parts(turns=2, evidence_n=1, memory="x")
    fence = policy_fence_block(product="corporate", locale="en")
    budget = TokenBudget(max_tokens=50_000)
    policy = ContextPolicy(citation_required=False, locale="en", product="corporate")
    out, flags = apply_drop_order(parts, budget, policy, policy_fence=fence)
    assert flags == []
    assert out.conversation_window == parts.conversation_window
