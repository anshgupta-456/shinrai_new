"""_mint.py — the ONE minting core every SHINRAI write tool goes through.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE MOAT, agent side. A write tool's ONLY effect is returning either:
  (A) an HMAC-signed approval draft (legacy / appliance — runtime holds MOAT_SECRET), or
  (B) an unsigned ActionIntent when SHINRAI_MOAT_UNSIGNED_INTENT=1 (B6 wedge —
      Core/desktop signs; runtime never holds the signing key).

The side effect physically cannot occur in this process (the artifact ships no
smtp/imap/caldav/http-write surface — see VENDOR.md, and the mutation-proof
gate AST-greps this package for I/O-sink imports).

Trust boundaries (sacred):
- ``tenant_id`` comes from the run session contextvar the Core BE bound at
  POST /v1/runs (key-gated; the model NEVER controls it). Empty → fail closed.
- ``product`` comes from the runtime home's process env (one home per product).
- ``MOAT_SECRET`` is read here per call only on path (A), never cached at import.
- Path (A) SELF-VERIFIES before returning. Path (B) never touches the secret.
"""
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from shinrai import moat_signer
from tools.registry import registry, tool_error, tool_result

DRAFT_MARKER = "__shinrai_approval_draft__"
INTENT_MARKER = "__shinrai_action_intent__"
# Core-owned default; the route re-checks expiry at landing via verify.
EXPIRY_MINUTES = 15
_VALID_PRODUCTS = ("corporate", "education")


def _unsigned_intent_mode() -> bool:
    v = (os.environ.get("SHINRAI_MOAT_UNSIGNED_INTENT") or "").strip().lower()
    return v in ("1", "true", "yes")


def _expires_at() -> str:
    """Strict-ISO UTC (the only form the moat verifier accepts)."""
    dt = datetime.now(timezone.utc) + timedelta(minutes=EXPIRY_MINUTES)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def mint_draft(action_kind: str, title: str, summary: str, body_fields: dict) -> str:
    """Build → (sign+self-verify | unsigned intent) → return tool result JSON."""
    if action_kind not in moat_signer.APPROVAL_ACTION_KINDS:
        # Defense in depth — the frozen union is also enforced at sign+verify.
        return tool_error(f"unknown action_kind: {action_kind}")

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

    # B6 wedge: emit unsigned ActionIntent — Core/desktop owns the signer.
    if _unsigned_intent_mode():
        return tool_result({
            INTENT_MARKER: True,
            "draft_id": draft_id,
            "action_kind": action_kind,
            "tenant_id": tenant_id,
            "product": product,
            "nonce": payload["nonce"],
            "expires_at": payload["expires_at"],
            "title": payload["title"],
            "summary": payload["summary"],
            "body": payload["body"],
            "next_step": (
                "Unsigned action intent created. SHINRAI will sign it locally "
                "and wait for the human's explicit approval — nothing has been "
                "sent or written. Do NOT retry."
            ),
        })

    secret = os.environ.get("MOAT_SECRET", "")
    if not secret:
        return tool_error(
            "approval minting unavailable: MOAT_SECRET not provisioned (fail-closed)"
        )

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
