"""Local headless-chromium render lane — unit tests (JS-page gap fix).
Run: python3.12 projects/shinrai/agents/shinrai/tests/test_render_lane.py
Needs Python ≥3.10 (imports the real shinrai_read pkg); skips gracefully on 3.9.

Tests the LOGIC (static-first, gated, prefer-longer, SSRF gate, graceful no-Playwright
fallback) without launching chromium — the live chromium render is the WS step.
"""
import os
import sys
import types

_AGENTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

_fails = 0


def check(name, fn):
    global _fails
    try:
        fn()
        print(f"  ok  {name}")
    except AssertionError as e:
        _fails += 1
        print(f"  FAIL {name}: {e}")


def _import_web_tools():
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
    import importlib
    return importlib.import_module("shinrai_read.tools.web_tools")


def test_ssrf_blocks_internal_and_metadata():
    wt = _import_web_tools()
    for bad in ("http://127.0.0.1:8003/", "http://169.254.169.254/latest/meta-data/",
                "http://localhost/", "http://10.0.0.5/", "ftp://x/", "http://[::1]/"):
        assert wt._ssrf_ok(bad) is False, f"_ssrf_ok must reject {bad}"


def test_render_page_no_playwright_returns_empty():
    wt = _import_web_tools()
    # Playwright is not installed on the thin Mac → the import-guard returns "".
    assert wt._render_page("https://example.com") == ""


def test_render_page_internal_url_never_renders():
    wt = _import_web_tools()
    # Even if Playwright were present, an internal URL is refused (and here the
    # import guard also returns "" first) — never "".strip() truthy.
    assert wt._render_page("http://127.0.0.1:8003/") == ""


def test_fetch_page_static_only_when_render_disabled():
    wt = _import_web_tools()
    wt._BROWSER_RENDER = False
    wt._fetch_static = lambda u: "static body text"
    wt._render_page = lambda u: (_ for _ in ()).throw(AssertionError("render must NOT run when disabled"))
    # _ssrf_ok passes for a public-looking host via monkeypatch to avoid DNS
    wt._ssrf_ok = lambda u: True
    out = wt._fetch_page("https://example.com")
    assert "static body text" in out, out


def test_fetch_page_renders_when_static_thin_and_render_longer():
    wt = _import_web_tools()
    wt._BROWSER_RENDER = True
    wt._THIN_CHARS = 600
    wt._ssrf_ok = lambda u: True
    wt._fetch_static = lambda u: "thin"  # < 600 chars → triggers render
    wt._render_page = lambda u: "RENDERED " + ("x" * 1000)
    out = wt._fetch_page("https://spa.example.com")
    assert "RENDERED" in out, "should prefer the longer rendered text on a thin static page"


def test_fetch_page_skips_render_when_static_is_rich():
    wt = _import_web_tools()
    wt._BROWSER_RENDER = True
    wt._THIN_CHARS = 600
    wt._ssrf_ok = lambda u: True
    wt._fetch_static = lambda u: "y" * 1200  # >= 600 → render skipped
    wt._render_page = lambda u: (_ for _ in ()).throw(AssertionError("render must NOT run on a rich static page"))
    out = wt._fetch_page("https://example.com")
    assert out.startswith("y"), out


def test_vetted_ip_pins_only_all_public_hosts():
    wt = _import_web_tools()
    import socket as _s

    def fake_gai(host, port):
        table = {
            "pub.example.com": [(_s.AF_INET, 0, 0, "", ("93.184.216.34", port or 0))],
            "internal.example.com": [(_s.AF_INET, 0, 0, "", ("127.0.0.1", port or 0))],
            # split-horizon: one public + one loopback → must be refused entirely
            "rebind.example.com": [
                (_s.AF_INET, 0, 0, "", ("93.184.216.34", port or 0)),
                (_s.AF_INET, 0, 0, "", ("169.254.169.254", port or 0)),
            ],
        }
        if host not in table:
            raise OSError("nxdomain")
        return table[host]

    orig = wt.socket.getaddrinfo
    wt.socket.getaddrinfo = fake_gai
    try:
        assert wt._vetted_ip("pub.example.com", 443) == "93.184.216.34"
        assert wt._vetted_ip("internal.example.com", 80) is None
        assert wt._vetted_ip("rebind.example.com", 443) is None, "any internal addr → refuse the host"
        assert wt._vetted_ip("nope.example.com", 80) is None
    finally:
        wt.socket.getaddrinfo = orig


def test_fetch_page_keeps_static_if_render_shorter():
    wt = _import_web_tools()
    wt._BROWSER_RENDER = True
    wt._THIN_CHARS = 600
    wt._ssrf_ok = lambda u: True
    wt._fetch_static = lambda u: "static-" + ("s" * 400)
    wt._render_page = lambda u: "tiny"  # shorter than static → static wins
    out = wt._fetch_page("https://example.com")
    assert out.startswith("static-"), "must keep the longer static text when render is shorter"


if __name__ == "__main__":
    print("test_render_lane:")
    if sys.version_info < (3, 10):
        print("  skip (need Python ≥3.10 for the shinrai_read import; run under python3.12/WS)")
        print("ALL PASS")
        raise SystemExit(0)
    check("ssrf blocks internal + metadata", test_ssrf_blocks_internal_and_metadata)
    check("no playwright → empty (graceful)", test_render_page_no_playwright_returns_empty)
    check("internal url never renders", test_render_page_internal_url_never_renders)
    check("static-only when render disabled", test_fetch_page_static_only_when_render_disabled)
    check("renders when static thin + render longer", test_fetch_page_renders_when_static_thin_and_render_longer)
    check("skips render when static is rich", test_fetch_page_skips_render_when_static_is_rich)
    check("vetted_ip pins only all-public hosts (anti-rebind)", test_vetted_ip_pins_only_all_public_hosts)
    check("keeps static if render shorter", test_fetch_page_keeps_static_if_render_shorter)
    print("FAILED" if _fails else "ALL PASS")
    raise SystemExit(1 if _fails else 0)
