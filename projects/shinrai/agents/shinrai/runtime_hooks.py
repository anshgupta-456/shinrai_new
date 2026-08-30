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

import inspect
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
    # The gate is only ironclad if it covers EVERY door. Installed here because
    # this function already runs on every run from the one api_server seam, so
    # the guard needs no second vendored edit.
    _install_web_toolset_guard()


_REFUSAL = (
    "web access is OFF for this turn. Ask the user to enable the 🌐 Web toggle "
    "and resend — do not retry. / 今回のターンはWeb接続がオフです。"
    "🌐 Webボタンを有効にして再送するようユーザーに依頼してください。"
)

_registry_unavailable = False


def _install_web_toolset_guard() -> None:
    """Wrap the VENDORED ``web`` toolset handlers with the same fail-closed gate.

    ``web_research`` is SHINRAI's own tool and checks ``web_disabled()`` itself.
    The vendored toolset (``web_search`` / ``web_extract``) did not, and the
    persona instruction was the only thing standing in front of it — which is
    probabilistic by construction. Proven live on 2026-08-30: with the globe
    OFF, one run correctly refused ``web_research`` while the very next run
    reached the network through ``web_search`` and answered from a live page.
    That is precisely the hole the ContextVar exists to close, and it stayed
    invisible for as long as no SearXNG backend existed to reach.

    Additive by construction: monkeypatches registry entries at runtime, edits
    no vendored source, and any failure leaves upstream behaviour untouched.

    Re-scanned every run rather than latched after the first: hermes discovers
    web plugins lazily, so a tool registered after the first run would sit
    permanently unguarded behind a one-shot flag. Each entry carries its own
    marker, so re-scanning costs a dict lookup and never double-wraps.
    """
    global _registry_unavailable
    if _registry_unavailable:
        return
    try:
        from tools.registry import registry  # vendored
    except Exception:
        _registry_unavailable = True
        return

    # Refuse the way web_research already does — as a tool ERROR, not as a normal
    # result that happens to contain the word "off". The frame carries the error
    # flag, so the refusal is visible to the SSE trace and to any gate that
    # measures whether a web call actually reached the network. A plain string
    # would score as a successful call in exactly the audit meant to catch this.
    try:
        from tools.registry import tool_error as _refuse
    except Exception:
        def _refuse(msg):  # vanilla fallback: the text still stops the model
            return msg

    def wrap(entry) -> None:
        inner = entry.handler
        if getattr(inner, "_shinrai_web_gated", False):
            return

        if entry.is_async:
            async def gated(*a, **kw):
                if web_disabled():
                    return _refuse(_REFUSAL)
                result = inner(*a, **kw)
                # The registered handler is often a plain lambda that RETURNS a
                # coroutine rather than being one, so await only what is
                # actually awaitable.
                if inspect.isawaitable(result):
                    return await result
                return result
        else:
            def gated(*a, **kw):
                if web_disabled():
                    return _refuse(_REFUSAL)
                return inner(*a, **kw)

        gated._shinrai_web_gated = True  # type: ignore[attr-defined]
        entry.handler = gated

    try:
        for name in registry.get_tool_names_for_toolset("web"):
            entry = registry.get_entry(name)
            if entry is not None:
                wrap(entry)
    except Exception:
        # Vanilla on any registry-shape change: the instruction gate still
        # applies, and web_research — the tool the persona steers to — keeps
        # its own check regardless of what happens here.
        pass


def web_disabled() -> bool:
    """True iff web access is OFF for the current run (web tools must refuse)."""
    return _web_disabled.get()


def set_web_disabled(disabled: bool) -> None:
    """Test/explicit setter for the per-run gate."""
    _web_disabled.set(bool(disabled))
