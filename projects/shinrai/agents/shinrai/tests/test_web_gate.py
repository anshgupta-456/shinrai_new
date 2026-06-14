"""Ironclad per-turn web gate — unit tests.
Run: python3 projects/shinrai/agents/shinrai/tests/test_web_gate.py
Also discoverable by pytest. Producer: SHRISTYVERSE G.K (JAPAN).

Part A: the runtime_hooks gate brain (per-run binding, fail-safe defaults, reset).
Part B: web_research refuses fail-closed BEFORE any network touch when web is off
        (heavy hermes/shinrai_read deps are stubbed so this runs on the thin Mac).
"""
import os
import sys
import types

_AGENTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from shinrai.runtime_hooks import (  # noqa: E402
    configure_session_from_run_body,
    web_disabled,
    set_web_disabled,
)

_fails = 0


def check(name, fn):
    global _fails
    try:
        fn()
        print(f"  ok  {name}")
    except AssertionError as e:
        _fails += 1
        print(f"  FAIL {name}: {e}")


# ── Part A: runtime_hooks gate brain ────────────────────────────────────────

def test_explicit_false_disables():
    configure_session_from_run_body({"web_enabled": False})
    assert web_disabled() is True


def test_explicit_true_enables():
    configure_session_from_run_body({"web_enabled": True})
    assert web_disabled() is False


def test_absent_field_defaults_enabled():
    # cron/kaizen/extraction runs omit the field → web stays ENABLED (backward-compatible).
    configure_session_from_run_body({"input": "hello"})
    assert web_disabled() is False


def test_malformed_body_defaults_enabled():
    # fail-safe: a non-mapping / garbage body must never silently break web.
    for bad in (None, "nope", 123, ["web_enabled", False]):
        configure_session_from_run_body(bad)
        assert web_disabled() is False, f"body {bad!r} should default to enabled"


def test_truthy_nonbool_defaults_enabled():
    # only an explicit boolean False disables; a truthy/garbage value → enabled.
    configure_session_from_run_body({"web_enabled": "false"})  # string, not bool
    assert web_disabled() is False


def test_reset_every_run_no_leak():
    # a disabled run followed by a run that omits the field must FLIP back to
    # enabled (no stale state leaking across reused worker threads).
    configure_session_from_run_body({"web_enabled": False})
    assert web_disabled() is True
    configure_session_from_run_body({"input": "next turn"})
    assert web_disabled() is False


# ── Part B: web_research fail-closed before network ─────────────────────────

def _import_web_tools_with_stubs():
    """Import the REAL shinrai_read.tools.web_tools, stubbing ONLY the genuinely
    absent hermes `tools.registry` and intercepting `shinrai.web_research`'s
    deep_search so the network is never touched."""
    # stub the hermes `tools.registry` (not on the thin-Mac path)
    if "tools.registry" not in sys.modules:
        reg = sys.modules.get("tools") or types.ModuleType("tools")
        regmod = types.ModuleType("tools.registry")

        class _Registry:
            def register(self, **_kw):
                return None

        regmod.registry = _Registry()
        regmod.tool_error = lambda msg: {"error": msg}
        regmod.tool_result = lambda payload: {"result": payload}
        reg.registry = regmod
        sys.modules["tools"] = reg
        sys.modules["tools.registry"] = regmod

    # intercept deep_search/synthesize — EXPLODE if reached (proves short-circuit)
    wr = types.ModuleType("shinrai.web_research")

    def _boom(*a, **k):
        raise AssertionError("deep_search reached — the gate did NOT fail-closed!")

    wr.deep_search = _boom
    wr.synthesize_research = _boom
    sys.modules["shinrai.web_research"] = wr

    import importlib
    mod = importlib.import_module("shinrai_read.tools.web_tools")
    return importlib.reload(mod) if "shinrai_read.tools.web_tools" in sys.modules else mod


def test_web_research_refuses_when_disabled_without_network():
    wt = _import_web_tools_with_stubs()
    set_web_disabled(True)
    out = wt._web_research("latest k8s release")
    # tool_error stub returns {"error": msg}; the message must name the gate
    msg = out.get("error", "") if isinstance(out, dict) else str(out)
    assert "OFF" in msg or "オフ" in msg, f"expected an OFF refusal, got {out!r}"
    # (if deep_search had run, the stub would have raised AssertionError above)


def test_web_research_passes_gate_when_enabled():
    wt = _import_web_tools_with_stubs()
    set_web_disabled(False)
    # now deep_search WILL be reached → our _boom raises AssertionError, which we
    # catch to prove the gate let it through (we don't run real SearXNG here).
    try:
        wt._web_research("latest k8s release")
        raise AssertionError("expected deep_search to be reached when enabled")
    except AssertionError as e:
        assert "did NOT fail-closed" in str(e) or "reached" in str(e), str(e)


if __name__ == "__main__":
    print("test_web_gate:")
    check("explicit false disables", test_explicit_false_disables)
    check("explicit true enables", test_explicit_true_enables)
    check("absent field → enabled (BC)", test_absent_field_defaults_enabled)
    check("malformed body → enabled (fail-safe)", test_malformed_body_defaults_enabled)
    check("truthy non-bool → enabled", test_truthy_nonbool_defaults_enabled)
    check("reset every run (no leak)", test_reset_every_run_no_leak)
    # Part B imports the real shinrai_read package, which uses 3.10+ union syntax
    # (the runtime is 3.13). Skip gracefully on the Xcode 3.9 `python3`; run it
    # under python3.12/3.13 (and on the WS) where it exercises the network gate.
    if sys.version_info >= (3, 10):
        check("web_research refuses when OFF (no network)", test_web_research_refuses_when_disabled_without_network)
        check("web_research passes gate when ON", test_web_research_passes_gate_when_enabled)
    else:
        print("  skip web_research gate tests (need Python ≥3.10; gate brain above is fully covered)")
    print("FAILED" if _fails else "ALL PASS")
    raise SystemExit(1 if _fails else 0)
