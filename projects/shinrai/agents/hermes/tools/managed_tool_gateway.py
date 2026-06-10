"""SHINRAI on-prem stub — the Nous managed tool-gateway is REMOVED from shipped SKUs.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Replaces upstream tools/managed_tool_gateway.py (hermes-agent @68a997f), which relayed
tool traffic (Firecrawl, OpenAI audio, Modal, …) through a Nous-hosted cloud gateway for
subscribers. In the SHINRAI artifact that relay does not exist: every resolver answers
"not available" (fail-closed), so callers (tts_tool, transcription_tools,
environments/managed_modal, hermes_cli/setup, nous_subscription) degrade to their
no-gateway paths and no cloud relay can ever be constructed.
"""
from __future__ import annotations

from typing import Any, Optional


def resolve_managed_tool_gateway(category: str, **kwargs: Any) -> Optional[dict]:
    """No managed gateway exists in this build."""
    return None


def is_managed_tool_gateway_ready(category: str, **kwargs: Any) -> bool:
    return False


def build_vendor_gateway_url(*args: Any, **kwargs: Any) -> str:
    return ""


def peek_nous_access_token(*args: Any, **kwargs: Any) -> Optional[str]:
    return None


def read_nous_access_token(*args: Any, **kwargs: Any) -> Optional[str]:
    return None
