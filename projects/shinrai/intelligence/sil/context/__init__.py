"""Public Context Builder API (P4-M6)."""

from __future__ import annotations

from sil.context.budget import apply_drop_order, default_token_budget, estimate_tokens
from sil.context.builder import assemble_context
from sil.context.fences import fence_untrusted, is_fenced, policy_fence_block
from sil.context.language import resolve_chat_locale

__all__ = [
    "apply_drop_order",
    "assemble_context",
    "default_token_budget",
    "estimate_tokens",
    "fence_untrusted",
    "is_fenced",
    "policy_fence_block",
    "resolve_chat_locale",
]
