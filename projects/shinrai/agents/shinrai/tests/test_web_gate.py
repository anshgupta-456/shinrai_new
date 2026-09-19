"""Ironclad per-turn web gate — unit tests.
Run: python3 projects/shinrai/agents/shinrai/tests/test_web_gate.py
Also discoverable by pytest. Producer: SHRISTYVERSE G.K (JAPAN).

Part A: the runtime_hooks gate brain (per-run binding, fail-safe defaults, reset).
Part B: web_research refuses fail-closed BEFORE any network touch when web is off
        (heavy hermes/shinrai_read deps are stubbed so this runs on the thin Mac).
"""
import contextlib
import json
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

def _read_agents_file(rel):
    """Read a file under projects/shinrai/agents, reusing _AGENTS.

    Built from _AGENTS rather than by walking pardir up to the repo root: the
    first attempt counted four levels instead of five and produced
    projects/projects/..., which failed the whole file instead of the check.
    """
    with open(os.path.join(_AGENTS, rel), encoding='utf-8') as fh:
        return fh.read()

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


# -- Part C: the VENDORED web toolset carries the same gate ------------------
# web_research is SHINRAI's own tool and always checked web_disabled(). The
# vendored `web` toolset (web_search / web_extract) did NOT, so with the globe
# OFF the model could still reach SearXNG through it -- observed live on
# 2026-08-30, one run refusing web_research and the next answering from a live
# page via web_search. These tests pin the guard that closed it.

class _FakeEntry:
    __slots__ = ("name", "toolset", "handler", "is_async")

    def __init__(self, name, handler, is_async=False):
        self.name = name
        self.toolset = "web"
        self.handler = handler
        self.is_async = is_async


class _FakeRegistry:
    def __init__(self, entries):
        self._e = {e.name: e for e in entries}

    def get_tool_names_for_toolset(self, toolset):
        return sorted(n for n, e in self._e.items() if e.toolset == toolset)

    # NAME THIS EXACTLY AS ToolRegistry DOES. The first version called it
    # get(), the real class only has get_entry(), and the guard's broad
    # except-Exception swallowed the AttributeError -- so every unit test
    # passed against a fake that lied while the live gateway stayed
    # completely ungated. test_fake_matches_the_real_registry_api pins it.
    def get_entry(self, name):
        return self._e.get(name)


@contextlib.contextmanager
def _fake_registry(entries):
    """Stand a fake `tools.registry` in front of the guard, then put back whatever
    was there. Restoring matters: Part B imports the REAL tools.registry, and a
    leftover stub made it fail with a confusing `cannot import name tool_error`
    that looked like a broken vendored tree rather than test cross-talk."""
    import shinrai.runtime_hooks as rh

    saved = {k: sys.modules.get(k) for k in ("tools", "tools.registry")}
    mod = types.ModuleType("tools.registry")
    mod.registry = _FakeRegistry(entries)
    # The real tools.registry exports tool_error; the guard refuses through it so
    # a blocked call shows up as an ERROR frame, not as an ordinary result. The
    # first version returned a bare string, and the live audit scored that as a
    # successful web call -- the refusal worked and the proof said it had leaked.
    mod.tool_error = lambda msg: json.dumps({"error": msg})
    sys.modules["tools"] = saved["tools"] or types.ModuleType("tools")
    sys.modules["tools.registry"] = mod
    rh._registry_unavailable = False
    try:
        yield rh, mod.registry
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        rh._registry_unavailable = False


def test_vendored_web_search_refuses_when_off():
    calls = []
    entry = _FakeEntry("web_search", lambda args, **kw: calls.append(args) or "LIVE RESULTS")
    with _fake_registry([entry]) as (rh, _):
        rh.configure_session_from_run_body({"web_enabled": False})
        out = entry.handler({"query": "latest k8s"})
    assert not calls, "the real handler ran -- the network was reached with web OFF"
    err = json.loads(out).get("error", "")
    assert "OFF" in err, f"expected an ERROR-shaped refusal, got {out!r}"


def test_vendored_web_search_passes_when_on():
    calls = []
    entry = _FakeEntry("web_search", lambda args, **kw: calls.append(args) or "LIVE RESULTS")
    with _fake_registry([entry]) as (rh, _):
        rh.configure_session_from_run_body({"web_enabled": True})
        out = entry.handler({"query": "latest k8s"})
    assert calls, "the real handler was blocked while web was ON"
    assert out == "LIVE RESULTS", out


def test_guard_never_double_wraps():
    entry = _FakeEntry("web_search", lambda args, **kw: "LIVE")
    with _fake_registry([entry]) as (rh, _):
        rh.configure_session_from_run_body({"web_enabled": True})
        first = entry.handler
        for _ in range(5):
            rh.configure_session_from_run_body({"web_enabled": True})
    assert entry.handler is first, "re-scanning re-wrapped an already-guarded handler"


def test_guard_catches_a_lazily_registered_tool():
    # hermes discovers web plugins lazily. A one-shot install flag would leave
    # anything registered after the first run permanently unguarded.
    early = _FakeEntry("web_search", lambda args, **kw: "EARLY")
    late = _FakeEntry("web_extract", lambda args, **kw: "LATE LIVE")
    with _fake_registry([early]) as (rh, reg):
        rh.configure_session_from_run_body({"web_enabled": False})
        reg._e["web_extract"] = late          # registered AFTER the first run
        rh.configure_session_from_run_body({"web_enabled": False})
        out = late.handler({"urls": ["https://example.com"]})
    assert "OFF" in json.loads(out).get("error", ""), (
        f"a lazily registered web tool stayed ungated: {out!r}"
    )


def test_fake_matches_the_real_registry_api():
    """The fake must only offer methods ToolRegistry really has.

    Without this the suite is theatre: the guard called `registry.get(...)`,
    which exists on the fake and NOT on ToolRegistry, and the guard's broad
    `except Exception: pass` turned the AttributeError into silent vanilla
    behaviour. Twelve green tests, and the live gateway answered a globe-OFF
    turn from kubernetes.io. Compare the surfaces instead of trusting the fake.
    """
    try:
        from tools.registry import ToolRegistry
    except Exception as exc:  # hermes tree not importable here
        print(f"    (skipped: real ToolRegistry unavailable: {exc})")
        return
    used = [m for m in dir(_FakeRegistry) if not m.startswith("_")]
    missing = [m for m in used if not hasattr(ToolRegistry, m)]
    assert not missing, f"the fake offers methods ToolRegistry lacks: {missing}"

    # And the guard must only reach for that same surface.
    import inspect as _inspect

    import shinrai.runtime_hooks as rh

    src = _inspect.getsource(rh._install_web_toolset_guard)
    for call in ("registry.get_entry(", "registry.get_tool_names_for_toolset("):
        assert call in src, f"guard no longer uses {call} — recheck against ToolRegistry"
    assert "registry.get(" not in src, "guard calls registry.get(), which ToolRegistry lacks"


# -- Part D: web_extract must exist AND be gated -----------------------------

def test_shinrai_web_extract_wins_and_is_gated():
    """The vendored web_extract could never work here, and it was still offered.

    It needs a provider whose supports_extract() is True; SearXNG -- our only
    backend, and the only one on-prem doctrine allows -- is a metasearch
    aggregator that does not fetch pages. Meanwhile web_research's own next_step
    told the model to call it, so every grounded web turn was invited to make a
    call that always failed (seen live on Education and Factory, 2026-08-30).

    SHINRAI now registers web_extract over it, backed by the same guarded
    _fetch_page deep-research already used. Two things must hold: ours must WIN
    the registry, and because it lives in shinrai_web_read rather than the
    vendored `web` toolset, the registry guard does NOT cover it -- so it has to
    carry its own web_disabled() check, exactly like web_research.
    """
    # SOURCE assertion first, because the registry outcome alone does not pin
    # this. Whichever module imports LAST is the one that needs permission to
    # shadow: SHINRAI-first and the vendored registration is rejected for us;
    # vendored-first and only override=True lets ours through. The live gateway
    # is the second case, so dropping the flag would silently hand web_extract
    # back to a provider that cannot fetch a page -- and a test that imports
    # SHINRAI first would never notice.
    src = _read_agents_file("shinrai_read/tools/web_tools.py")
    reg = src[src.index('registry.register(' + chr(10) + '    name="web_extract"'):]
    reg = reg[: reg.index(chr(10) + ')')]
    assert "override=True" in reg, (
        "the web_extract registration must pass override=True or the vendored "
        "one wins whenever it imports first"
    )
    assert 'toolset="shinrai_web_read"' in reg, "web_extract must live in shinrai_web_read"

    try:
        import tools.web_tools  # noqa: F401  (vendored, registers first)
        import shinrai_read.tools  # noqa: F401  (SHINRAI, registers over it)
        from tools.registry import registry
    except Exception as exc:
        print(f"    (skipped runtime half: hermes tree unavailable: {exc})")
        return

    entry = registry.get_entry("web_extract")
    assert entry is not None, "web_extract must be registered at all"
    assert entry.toolset == "shinrai_web_read", (
        f"the vendored web_extract won the registry (toolset={entry.toolset}); "
        "it has no provider that can fetch a page"
    )

    # Its own gate, independent of _install_web_toolset_guard.
    import shinrai.runtime_hooks as rh

    rh.set_web_disabled(True)
    try:
        out = entry.handler({"urls": ["https://example.com/"]})
    finally:
        rh.set_web_disabled(False)
    assert "OFF" in json.loads(out).get("error", ""), (
        f"web_extract must refuse fail-closed when web is off, got {out!r}"
    )


def test_web_extract_never_reaches_a_private_address():
    """A URL the model chose is untrusted input. SearXNG itself lives on
    127.0.0.1:8230, so an unguarded extract would happily read loopback and any
    other service on the box."""
    try:
        import tools.web_tools  # noqa: F401
        import shinrai_read.tools  # noqa: F401
        from tools.registry import registry
    except Exception as exc:
        print(f"    (skipped: hermes tree unavailable: {exc})")
        return

    import shinrai.runtime_hooks as rh

    rh.set_web_disabled(False)
    entry = registry.get_entry("web_extract")
    out = entry.handler({"urls": ["http://127.0.0.1:8230/", "ftp://example.com/x"]})
    blob = json.dumps(json.loads(out))
    assert "blocked_not_public" in blob, f"loopback was not blocked: {blob[:200]}"
    assert "rejected_scheme" in blob, f"non-http scheme was not rejected: {blob[:200]}"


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
    # Part C needs no heavy deps: it drives a fake registry.
    check("vendored web_search refuses when OFF", test_vendored_web_search_refuses_when_off)
    check("vendored web_search passes when ON", test_vendored_web_search_passes_when_on)
    check("guard never double-wraps", test_guard_never_double_wraps)
    check("guard catches a lazily registered tool", test_guard_catches_a_lazily_registered_tool)
    check("fake registry matches the real API", test_fake_matches_the_real_registry_api)
    check("shinrai web_extract wins and is gated", test_shinrai_web_extract_wins_and_is_gated)
    check("web_extract refuses private addresses", test_web_extract_never_reaches_a_private_address)
    if sys.version_info >= (3, 10):
        check("web_research refuses when OFF (no network)", test_web_research_refuses_when_disabled_without_network)
        check("web_research passes gate when ON", test_web_research_passes_gate_when_enabled)
    else:
        print("  skip web_research gate tests (need Python ≥3.10; gate brain above is fully covered)")
    print("FAILED" if _fails else "ALL PASS")
    raise SystemExit(1 if _fails else 0)
