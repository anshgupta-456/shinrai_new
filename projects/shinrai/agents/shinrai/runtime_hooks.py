"""runtime_hooks.py — additive per-run overlay for the SHINRAI runtime.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The 🌐 web toggle has an INSTRUCTION gate in the persona (probabilistic — a
prompt-injected "call web_research" from untrusted content could still fire it).
This module is the IRONCLAD half: the Core BE rides ``web_enabled`` in the
/v1/runs body; an additive seam in the vendored api_server calls
``configure_session_from_run_body(body)`` for every run, which binds it to a
module-level ContextVar. ``web_research`` (and any web tool) checks
``web_disabled()`` at the top and refuses fail-closed when off — so no prompt
injection can reach SearXNG.

Why a SEPARATE ContextVar (not the hermes session env): ``get_session_env`` only
resolves keys in the vendored ``_VAR_MAP`` — adding one there would be a vendored
source edit (forbidden). An overlay ContextVar keeps this fully additive.

Defaults are BACKWARD-COMPATIBLE + fail-safe:
- web_enabled absent in the body  → enabled  (cron/kaizen/extraction runs that
  never set it keep working; they don't call web tools anyway).
- the var is set EVERY run        → a reused worker thread can never leak a
  previous turn's gate state into the next.
"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Any, Mapping

# True = web is DISABLED for the current run. Default False = enabled (BC).
_web_disabled: ContextVar[bool] = ContextVar("shinrai_web_disabled", default=False)


def configure_session_from_run_body(body: Any) -> None:
    """Bind the per-run web gate from the /v1/runs body. Called for EVERY run by
    the additive api_server seam (no leak across reused worker threads).

    Fail-safe: anything other than an explicit ``web_enabled: false`` leaves web
    ENABLED — including a malformed/absent body — so this overlay can never
    silently break web for runs that legitimately use it.
    """
    enabled = True
    if isinstance(body, Mapping):
        val = body.get("web_enabled", True)
        # Only an explicit boolean False (or its absence-default True) governs;
        # a truthy/garbage value defaults to enabled rather than misfiring.
        enabled = False if val is False else True
    _web_disabled.set(not enabled)


def web_disabled() -> bool:
    """True iff web access is OFF for the current run (web tools must refuse)."""
    return _web_disabled.get()


def set_web_disabled(disabled: bool) -> None:
    """Test/explicit setter for the per-run gate."""
    _web_disabled.set(bool(disabled))
