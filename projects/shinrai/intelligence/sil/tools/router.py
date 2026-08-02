"""Tool router — validate allowlist + dispatch read/mint (P4-M7)."""

from __future__ import annotations

from typing import Any

from sil.dto.tools import ToolCall, ToolResult, ToolSession
from sil.errors import ValidationError
from sil.intent.sanitize import assert_no_digest_fields
from sil.tools.allowlists import (
    classify_call_name,
    intersect_allowlist,
    product_allowlist,
)
from sil.tools.mint_adapter import MintAdapter
from sil.tools.read_adapter import ReadAdapter


class ToolRouter:
    """ToolPort implementation: product walls + read/mint dispatch. No land."""

    def __init__(
        self,
        *,
        read: ReadAdapter | None = None,
        mint: MintAdapter | None = None,
    ) -> None:
        self.read = read or ReadAdapter()
        self.mint = mint or MintAdapter()

    def invoke_read(
        self,
        call: ToolCall,
        *,
        session: ToolSession,
        allowlist: tuple[str, ...],
    ) -> ToolResult:
        call = self._normalize(call, expect="read")
        self._authorize(call, session=session, allowlist=allowlist)
        return self.read.invoke(call, session=session)

    def invoke_mint(
        self,
        call: ToolCall,
        *,
        session: ToolSession,
        allowlist: tuple[str, ...],
    ) -> ToolResult:
        call = self._normalize(call, expect="mint")
        self._authorize(call, session=session, allowlist=allowlist)
        return self.mint.invoke(call, session=session)

    def invoke(
        self,
        call: ToolCall,
        *,
        session: ToolSession,
        allowlist: tuple[str, ...],
    ) -> ToolResult:
        cls = classify_call_name(call.name)
        normalized = ToolCall(name=call.name.strip(), args=dict(call.args), tool_class=cls)
        if cls == "read":
            return self.invoke_read(normalized, session=session, allowlist=allowlist)
        return self.invoke_mint(normalized, session=session, allowlist=allowlist)

    def _normalize(self, call: ToolCall, *, expect: str) -> ToolCall:
        cls = classify_call_name(call.name)
        if cls != expect:
            raise ValidationError(
                "sil.tools.class_mismatch",
                f"tool {call.name!r} is {cls}, expected {expect}",
                field="tool_class",
            )
        assert_no_digest_fields(call.args, where="tool_args")
        # Session fields must not be forged via args.
        for banned in ("tenant_id", "product", "user_id", "moat_secret", "token"):
            if banned in call.args:
                raise ValidationError(
                    "sil.tools.session_smuggle",
                    f"tool args must not include {banned}",
                    field=banned,
                )
        return ToolCall(name=call.name.strip(), args=dict(call.args), tool_class=cls)

    def _authorize(
        self,
        call: ToolCall,
        *,
        session: ToolSession,
        allowlist: tuple[str, ...],
    ) -> None:
        if not session.tenant_id or not session.user_id:
            raise ValidationError(
                "sil.tools.unbound_session",
                "tenant_id and user_id required",
                field="session",
            )
        # Effective = product wall ∩ node allowlist (model cannot escalate).
        effective = intersect_allowlist(session.product, list(allowlist))
        # Also enforce product default wall even if node allowlist is wider.
        product_wall = set(product_allowlist(session.product))
        if call.name not in product_wall:
            raise ValidationError(
                "sil.tools.product_wall",
                f"tool {call.name!r} forbidden for product {session.product}",
                field="name",
            )
        if call.name not in set(effective):
            raise ValidationError(
                "sil.tools.not_allowlisted",
                f"tool {call.name!r} not in effective allowlist",
                field="name",
            )


def default_tool_port() -> ToolRouter:
    return ToolRouter()


def calls_from_node_inputs(inputs: dict[str, Any]) -> list[ToolCall]:
    """Parse tool.invoke node inputs into ToolCall list."""
    raw = inputs.get("calls") or inputs.get("tool_calls") or []
    if not isinstance(raw, list):
        return []
    out: list[ToolCall] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("tool") or "")
        args = item.get("args") or item.get("arguments") or {}
        if not isinstance(args, dict):
            args = {}
        if not name:
            continue
        cls = classify_call_name(name)
        out.append(ToolCall(name=name, args=dict(args), tool_class=cls))
    # Single-tool shorthand
    if not out and inputs.get("tool"):
        name = str(inputs["tool"])
        raw_args = inputs.get("args")
        parsed_args: dict[str, Any] = dict(raw_args) if isinstance(raw_args, dict) else {}
        cls = classify_call_name(name)
        out.append(ToolCall(name=name, args=parsed_args, tool_class=cls))
    return out
