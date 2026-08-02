"""Product tool allowlists (P4-M7). Canonical source for planner + ToolPort."""

from __future__ import annotations

import os
from typing import Final, Literal

from sil.dto.session import Product
from sil.dto.tools import ToolClass
from sil.errors import ValidationError

# Read tools — UNTRUSTED fence; no moat.
READ_TOOLS: Final[frozenset[str]] = frozenset(
    {
        "shinrai_files_read",
        "shinrai_brain_search",
        "shinrai_email_read",
        "shinrai_calendar_read",
    }
)

# Mint-only write tools — HMAC draft only; never land/send in SIL.
MINT_TOOLS: Final[frozenset[str]] = frozenset(
    {
        "shinrai_send_email",
        "shinrai_calendar_create",
        "shinrai_meetings_minutes_writeback",
        "shinrai_grading_draft",
        "shinrai_exams_draft",
    }
)

# Hard-forbidden: land/approve/execute side effects (moat stays in Core).
FORBIDDEN_TOOLS: Final[frozenset[str]] = frozenset(
    {
        "shinrai_approve",
        "shinrai_land",
        "shinrai_send",  # bare send without mint
        "approve",
        "land",
        "action_execute",
        "moat_land",
    }
)

_DEFAULT_ALLOWLISTS: dict[Product, tuple[str, ...]] = {
    "corporate": (
        "shinrai_send_email",
        "shinrai_calendar_create",
        "shinrai_meetings_minutes_writeback",
        "shinrai_files_read",
        "shinrai_brain_search",
        "shinrai_email_read",
        "shinrai_calendar_read",
    ),
    "education": (
        "shinrai_files_read",
        "shinrai_brain_search",
        "shinrai_grading_draft",
        "shinrai_exams_draft",
    ),
    "factory": (
        "shinrai_files_read",
        "shinrai_brain_search",
    ),
}


def tool_class_of(name: str) -> ToolClass | None:
    if name in READ_TOOLS:
        return "read"
    if name in MINT_TOOLS:
        return "mint"
    return None


def assert_safe_tool_name(name: str) -> None:
    if not name or not name.strip():
        raise ValidationError("sil.tools.empty_name", "tool name required", field="name")
    n = name.strip()
    if n in FORBIDDEN_TOOLS or "land" in n.lower() or "approve" in n.lower():
        raise ValidationError(
            "sil.tools.forbidden",
            f"tool {n!r} is forbidden in SIL (moat land/approve is Core-only)",
            field="name",
        )
    if "digest" in n.lower() or "/" in n or "\\" in n:
        raise ValidationError(
            "sil.tools.unsafe_name",
            f"unsafe tool name: {n!r}",
            field="name",
        )


def product_allowlist(product: Product | str) -> tuple[str, ...]:
    prod: Product
    if product not in {"corporate", "education", "factory"}:
        raise ValidationError(
            "sil.tools.bad_product",
            f"unknown product: {product!r}",
            field="product",
        )
    prod = product  # type: ignore[assignment]
    env_key = {
        "corporate": "SIL_TOOL_ALLOWLIST_CORPORATE",
        "education": "SIL_TOOL_ALLOWLIST_EDUCATION",
        "factory": "SIL_TOOL_ALLOWLIST_FACTORY",
    }[prod]
    raw = os.environ.get(env_key, "").strip()
    if raw:
        tools = tuple(t.strip() for t in raw.split(",") if t.strip())
        for t in tools:
            assert_safe_tool_name(t)
            if tool_class_of(t) is None:
                raise ValidationError(
                    "sil.tools.unknown",
                    f"allowlist entry not a known read/mint tool: {t!r}",
                    field="allowlist",
                )
        return tools
    return _DEFAULT_ALLOWLISTS[prod]


def intersect_allowlist(
    product: Product | str,
    requested: tuple[str, ...] | list[str] | None,
) -> tuple[str, ...]:
    """
    Effective allowlist = product default ∩ requested (if provided).
    Model cannot escalate beyond product wall.
    """
    base = set(product_allowlist(product))
    if requested is None:
        return tuple(sorted(base))
    req = {str(t).strip() for t in requested if str(t).strip()}
    for t in req:
        assert_safe_tool_name(t)
    # Intersection only — extras in requested are silently dropped (no escalate).
    return tuple(sorted(base & req))


def classify_call_name(name: str) -> ToolClass:
    assert_safe_tool_name(name)
    cls = tool_class_of(name.strip())
    if cls is None:
        raise ValidationError(
            "sil.tools.unknown",
            f"unknown tool: {name!r}",
            field="name",
        )
    return cls


ProductLiteral = Literal["corporate", "education", "factory"]
