"""Read-tools adapter — Core read channel; outputs UNTRUSTED-fenced."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from sil.context.fences import fence_untrusted
from sil.dto.tools import ToolCall, ToolResult, ToolSession
from sil.errors import ValidationError


class ReadAdapter:
    """HTTP read channel. Never mint/land."""

    def __init__(self, endpoint: str | None = None, *, timeout_s: float = 30.0) -> None:
        self.endpoint = (
            endpoint
            if endpoint is not None
            else os.environ.get("SIL_TOOL_READ_ENDPOINT", "").strip()
        )
        self.timeout_s = timeout_s

    def invoke(self, call: ToolCall, *, session: ToolSession) -> ToolResult:
        if call.tool_class != "read":
            raise ValidationError(
                "sil.tools.not_read",
                f"read adapter cannot run {call.tool_class} tool",
                field="tool_class",
            )
        if not self.endpoint:
            payload = json.dumps(
                {"tool": call.name, "args": call.args, "stub": True, "results": []},
                ensure_ascii=False,
            )
            return ToolResult(
                ok=True,
                fenced_payload=fence_untrusted(payload, source=f"tool:{call.name}"),
                tool_class="read",
                raw_meta={"stub": True},
            )
        body = {
            "tool": call.name,
            "args": call.args,
            "tenant_id": session.tenant_id,
            "product": session.product,
            "user_id": session.user_id,
            "run_id": session.run_id,
        }
        try:
            raw = self._post(body)
        except Exception as exc:
            return ToolResult(
                ok=False,
                fenced_payload=fence_untrusted(str(exc), source=f"tool_error:{call.name}"),
                error=str(exc),
                error_code="sil.tools.read_failed",
                tool_class="read",
            )
        text = json.dumps(raw, ensure_ascii=False) if isinstance(raw, dict) else str(raw)
        return ToolResult(
            ok=True,
            fenced_payload=fence_untrusted(text, source=f"tool:{call.name}"),
            tool_class="read",
            raw_meta=raw if isinstance(raw, dict) else {},
        )

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint,
            data=data,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                parsed = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"read HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"read connection: {exc.reason}") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("read endpoint returned non-object")
        return parsed
