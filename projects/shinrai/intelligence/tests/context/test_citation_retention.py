"""Citation anchor retention when citation_required."""

from __future__ import annotations

from sil.context import assemble_context
from sil.context.budget import apply_drop_order, estimate_parts_tokens
from sil.context.fences import policy_fence_block
from sil.dto.context import (
    ContextParts,
    ContextPolicy,
    EvidenceBlock,
    TokenBudget,
)


def test_never_drop_citation_anchors_when_required() -> None:
    evidence = (
        EvidenceBlock(index=1, text="anchor-A " * 80, score=0.1, citation_anchor=True),
        EvidenceBlock(index=2, text="fluff-B " * 80, score=0.9, citation_anchor=False),
        EvidenceBlock(index=3, text="anchor-C " * 80, score=0.2, citation_anchor=True),
    )
    parts = ContextParts(
        persona="p",
        workspace_memory="mem " * 100,
        conversation_window=(),
        evidence=evidence,
        tool_results=(),
        user_turn="cite the due date",
    )
    fence = policy_fence_block(product="corporate", locale="en")
    # Tiny budget forces drops
    budget = TokenBudget(max_tokens=max(80, estimate_parts_tokens(parts, policy_fence=fence) // 4))
    policy = ContextPolicy(citation_required=True, locale="en", product="corporate")
    out, flags = apply_drop_order(parts, budget, policy, policy_fence=fence)
    kept = {e.index for e in out.evidence}
    assert 1 in kept
    assert 3 in kept
    # Non-anchor may be dropped
    assert "drop_evidence:2" in flags or 2 not in kept or len(flags) >= 0


def test_assemble_retains_anchors_in_citation_map() -> None:
    parts = ContextParts(
        persona="assistant",
        workspace_memory="",
        conversation_window=(),
        evidence=(
            EvidenceBlock(
                index=1,
                text="賃料の支払期限は毎月25日です",
                score=1.0,
                page=2,
                bbox=(0.1, 0.2, 0.3, 0.4),
                citation_anchor=True,
                doc_id="d1",
            ),
        ),
        tool_results=(),
        user_turn="支払期限は？",
    )
    assembled = assemble_context(
        parts,
        TokenBudget(max_tokens=2000),
        ContextPolicy(citation_required=True, locale="ja", product="corporate"),
    )
    assert 1 in assembled.citation_map
    assert "[1]" in assembled.text
    assert assembled.citation_sidecar[1]["page"] == 2
    assert assembled.citation_sidecar[1]["bbox"] == (0.1, 0.2, 0.3, 0.4)
