"""UNTRUSTED fence tests."""

from __future__ import annotations

from sil.context import assemble_context, fence_untrusted, is_fenced
from sil.context.fences import UNTRUSTED_CLOSE, UNTRUSTED_OPEN
from sil.dto.context import (
    ContextParts,
    ContextPolicy,
    EvidenceBlock,
    TokenBudget,
    ToolResultBlock,
)


def test_fence_untrusted_wraps() -> None:
    out = fence_untrusted("hello from web", source="web")
    assert UNTRUSTED_OPEN in out
    assert UNTRUSTED_CLOSE in out
    assert "source=web" in out
    assert "hello from web" in out
    assert is_fenced(out)


def test_empty_not_fenced() -> None:
    assert fence_untrusted("   ") == ""


def test_assemble_fences_tools_and_evidence() -> None:
    parts = ContextParts(
        persona="p",
        workspace_memory="",
        conversation_window=(),
        evidence=(EvidenceBlock(index=1, text="doc chunk", score=1.0),),
        tool_results=(ToolResultBlock(text="tool payload", source="email_read"),),
        user_turn="summarize",
    )
    assembled = assemble_context(
        parts,
        TokenBudget(max_tokens=4000),
        ContextPolicy(citation_required=True, locale="en", product="corporate"),
    )
    assert UNTRUSTED_OPEN in assembled.text
    assert "tool payload" in assembled.text
    assert "doc chunk" in assembled.text
    assert assembled.text.count(UNTRUSTED_OPEN) >= 2
