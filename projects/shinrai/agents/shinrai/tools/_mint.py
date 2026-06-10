"""_mint.py — the ONE minting core every SHINRAI write tool goes through.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE MOAT, agent side. A write tool's ONLY effect is returning an HMAC-signed
approval draft; the side effect physically cannot occur in this process (the
artifact ships no smtp/imap/caldav/http-write surface — see VENDOR.md, and the
mutation-proof gate AST-greps this package for I/O-sink imports).

Trust boundaries (sacred):
- ``tenant_id`` comes from the run session contextvar the Core BE bound at
  POST /v1/runs (key-gated; the model NEVER controls it). Empty → fail closed.
- ``product`` comes from the runtime home's process env (one home per product).
- ``MOAT_SECRET`` is read here per call, never cached at import (a home
  without the secret mints nothing — fail closed, not fail open).
- Every mint SELF-VERIFIES before returning: a signer that produces a token
  the verifier rejects must surface NOW, in the agent, not at landing.
"""
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from shinrai import moat_signer
from tools.registry import registry, tool_error, tool_result

DRAFT_MARKER = "__shinrai_approval_draft__"
# Core-owned default; the route re-checks expiry at landing via verify.
EXPIRY_MINUTES = 15
_VALID_PRODUCTS = ("corporate", "education")


def _expires_at() -> str:
    """Strict-ISO UTC (the only form the moat verifier accepts)."""
    dt = datetime.now(timezone.utc) + timedelta(minutes=EXPIRY_MINUTES)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def mint_draft(action_kind: str, title: str, summary: str, body_fields: dict) -> str:
    """Build → sign → SELF-VERIFY → return the approval-draft tool result."""
    if action_kind not in moat_signer.APPROVAL_ACTION_KINDS:
        # Defense in depth — the frozen union is also enforced at sign+verify.
        return tool_error(f"unknown action_kind: {action_kind}")

    secret = os.environ.get("MOAT_SECRET", "")
    if not secret:
        return tool_error(
            "approval minting unavailable: MOAT_SECRET not provisioned (fail-closed)"
        )

    from gateway.session_context import get_session_env

    tenant_id = get_session_env("HERMES_SESSION_USER_ID", "")
    if not tenant_id:
        return tool_error(
            "approval minting unavailable: no tenant bound to this run (fail-closed)"
        )
    product = os.environ.get("SHINRAI_PRODUCT", "")
    if product not in _VALID_PRODUCTS:
        return tool_error(
            "approval minting unavailable: SHINRAI_PRODUCT not set (fail-closed)"
        )

    draft_id = "draft_" + secrets.token_hex(16)
    payload = {
        "action_kind": action_kind,
        "tenant_id": tenant_id,
        "product": product,
        "draft_id": draft_id,
        "nonce": secrets.token_hex(16),
        "expires_at": _expires_at(),
        "title": str(title or "")[:300],
        "summary": str(summary or "")[:2000],
        # Structured body collapses to ONE string scalar (the moat payload is
        # string/bool leaves only); Core re-parses after verify.
        "body": json.dumps(body_fields or {}, ensure_ascii=False, sort_keys=True),
    }
    token = moat_signer.sign_approval_token(payload, secret)
    if moat_signer.verify_approval_token(token, secret) is None:
        return tool_error("approval minting failed self-verify (fail-closed)")

    return tool_result({
        DRAFT_MARKER: True,
        "draft_id": draft_id,
        "action_kind": action_kind,
        "title": payload["title"],
        "summary": payload["summary"],
        "token": token,
        "expires_at": payload["expires_at"],
        "next_step": (
            "Draft created. It is now waiting for the human's explicit approval "
            "in SHINRAI — nothing has been sent or written. Do NOT retry."
        ),
    })


def register_mint_tool(
    *,
    action_kind: str,
    toolset: str,
    description: str,
    properties: dict,
    required: list,
    title_of,
    summary_of,
    emoji: str = "🔏",
) -> None:
    """Register one mint-only tool (tool name == action_kind, 1:1 with the
    frozen union so the Core allowlist mirrors it)."""

    def _handler(args, **_kw):
        args = args or {}
        missing = [k for k in required if not str(args.get(k, "")).strip()]
        if missing:
            return tool_error(f"missing required field(s): {', '.join(missing)}")
        body = {k: str(args.get(k, "")) for k in properties}
        return mint_draft(action_kind, title_of(args), summary_of(args), body)

    registry.register(
        name=action_kind,
        toolset=toolset,
        schema={
            "name": action_kind,
            "description": description
            + "\n\nThis NEVER performs the action itself: it mints a draft that "
            "a human must approve in SHINRAI before anything happens "
            "(approve-then-send, 信頼). Call it once per intended action.",
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
        handler=_handler,
        emoji=emoji,
    )
