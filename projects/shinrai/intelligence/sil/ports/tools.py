"""ToolPort protocol (P4-M7)."""

from __future__ import annotations

from typing import Protocol

from sil.dto.tools import ToolCall, ToolResult, ToolSession


class ToolPort(Protocol):
    def invoke_read(
        self,
        call: ToolCall,
        *,
        session: ToolSession,
        allowlist: tuple[str, ...],
    ) -> ToolResult: ...

    def invoke_mint(
        self,
        call: ToolCall,
        *,
        session: ToolSession,
        allowlist: tuple[str, ...],
    ) -> ToolResult: ...

    def invoke(
        self,
        call: ToolCall,
        *,
        session: ToolSession,
        allowlist: tuple[str, ...],
    ) -> ToolResult: ...
