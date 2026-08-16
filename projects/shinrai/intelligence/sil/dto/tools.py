"""Tool DTOs (P4-M7). Mint returns draft meta only — never land tokens."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ToolClass = Literal["read", "mint"]


@dataclass(frozen=True, slots=True)
class ToolCall:
    name: str
    args: dict[str, Any]
    tool_class: ToolClass


@dataclass(frozen=True, slots=True)
class ApprovalDraftMeta:
    """Surfaced to FE / events. No HMAC token, no land capability."""

    draft_id: str
    action_kind: str
    tool_name: str
    # Explicitly absent: signature, token, land_url


@dataclass(frozen=True, slots=True)
class ToolResult:
    ok: bool
    fenced_payload: str
    error: str | None = None
    error_code: str | None = None
    draft: ApprovalDraftMeta | None = None
    tool_class: ToolClass | None = None
    raw_meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ToolSession:
    """Trusted session binding — never taken from model args alone."""

    tenant_id: str
    product: str
    user_id: str
    run_id: str
