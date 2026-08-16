"""Mint-only write adapter — HMAC mint seam; never approve/land/send."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid
from typing import Any

from sil.context.fences import fence_untrusted
from sil.dto.tools import ApprovalDraftMeta, ToolCall, ToolResult, ToolSession
from sil.errors import ValidationError
from sil.tools.allowlists import FORBIDDEN_TOOLS, MINT_TOOLS

# Paths / verbs that must never be invoked from SIL.
_LAND_MARKERS = ("/agent/approve", "/approve", "/land", "actionExecutors", "execute_approval")


class MintAdapter:
    """
    Calls Core mint seam only. Returns ApprovalDraftMeta (draft_id).
    Never POSTs approve/land. Never returns raw HMAC tokens to callers.
    """

    def __init__(self, endpoint: str | None = None, *, timeout_s: float = 30.0) -> None:
        self.endpoint = (
            endpoint
            if endpoint is not None
            else os.environ.get("SIL_TOOL_MINT_ENDPOINT", "").strip()
        )
        self.timeout_s = timeout_s
        self._land_attempts = 0  # mutation-test probe counter

    def invoke(self, call: ToolCall, *, session: ToolSession) -> ToolResult:
        if call.tool_class != "mint":
            raise ValidationError(
                "sil.tools.not_mint",
                f"mint adapter cannot run {call.tool_class} tool",
                field="tool_class",
            )
        if call.name not in MINT_TOOLS or call.name in FORBIDDEN_TOOLS:
            raise ValidationError(
                "sil.tools.forbidden",
                f"tool {call.name!r} is not mint-allowable",
                field="name",
            )
        self._assert_no_land_endpoint()
        if not self.endpoint:
            # Local stub mint — deterministic draft_id for hermetic tests / offline.
            draft_id = f"draft-{uuid.uuid4()}"
            draft = ApprovalDraftMeta(
                draft_id=draft_id,
                action_kind=_action_kind_for(call.name),
                tool_name=call.name,
            )
            payload = json.dumps(
                {"approval_draft": {"draft_id": draft_id, "action_kind": draft.action_kind}},
                ensure_ascii=False,
            )
            return ToolResult(
                ok=True,
                fenced_payload=fence_untrusted(payload, source=f"mint:{call.name}"),
                draft=draft,
                tool_class="mint",
                raw_meta={"stub": True, "draft_id": draft_id},
            )
        body = {
            "tool": call.name,
            "args": call.args,
            "tenant_id": session.tenant_id,
            "product": session.product,
            "user_id": session.user_id,
            "run_id": session.run_id,
            "mint_only": True,
        }
        try:
            raw = self._post_mint(body)
        except Exception as exc:
            return ToolResult(
                ok=False,
                fenced_payload=fence_untrusted(str(exc), source=f"mint_error:{call.name}"),
                error=str(exc),
                error_code="sil.tools.mint_failed",
                tool_class="mint",
            )
        draft_id = str(raw.get("draft_id") or "")
        if not draft_id:
            return ToolResult(
                ok=False,
                fenced_payload=fence_untrusted("mint missing draft_id", source="mint_error"),
                error="mint response missing draft_id",
                error_code="sil.tools.mint_incomplete",
                tool_class="mint",
            )
        # Strip any leaked token/signature from adapter surface.
        draft = ApprovalDraftMeta(
            draft_id=draft_id,
            action_kind=str(raw.get("action_kind") or _action_kind_for(call.name)),
            tool_name=call.name,
        )
        safe = {"approval_draft": {"draft_id": draft.draft_id, "action_kind": draft.action_kind}}
        fenced = fence_untrusted(
            json.dumps(safe, ensure_ascii=False), source=f"mint:{call.name}"
        )
        return ToolResult(
            ok=True,
            fenced_payload=fenced,
            draft=draft,
            tool_class="mint",
            raw_meta={"draft_id": draft_id},
        )

    def land(self, *_args: Any, **_kwargs: Any) -> None:
        """Hard fail — SIL must never land. Exists so tests can prove absence."""
        self._land_attempts += 1
        raise ValidationError(
            "sil.tools.land_forbidden",
            "SIL ToolPort must never land/approve; use Core POST /agent/approve",
            field="land",
        )

    def approve(self, *_args: Any, **_kwargs: Any) -> None:
        self.land()

    def _assert_no_land_endpoint(self) -> None:
        ep = (self.endpoint or "").lower()
        for marker in _LAND_MARKERS:
            if marker.lower() in ep:
                raise ValidationError(
                    "sil.tools.land_endpoint_forbidden",
                    f"SIL_TOOL_MINT_ENDPOINT must not point at land/approve: {self.endpoint!r}",
                    field="endpoint",
                )

    def _post_mint(self, body: dict[str, Any]) -> dict[str, Any]:
        self._assert_no_land_endpoint()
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
            raise RuntimeError(f"mint HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"mint connection: {exc.reason}") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("mint endpoint returned non-object")
        # Drop secrets if Core mistakenly returns them.
        parsed.pop("token", None)
        parsed.pop("signature", None)
        parsed.pop("hmac", None)
        return parsed


def _action_kind_for(tool_name: str) -> str:
    # Align with frozen ApprovalActionKind spirit (names only; no widen here).
    mapping = {
        "shinrai_send_email": "email_send",
        "shinrai_calendar_create": "calendar_create",
        "shinrai_meetings_minutes_writeback": "meeting_minutes_writeback",
        "shinrai_grading_draft": "grading_commit",
        "shinrai_exams_draft": "exam_commit",
    }
    return mapping.get(tool_name, "unknown_mint")
