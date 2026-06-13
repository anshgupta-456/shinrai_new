"""Unit tests for the genius deep web search core (zero deps — fake SearXNG).
Run: python3 projects/shinrai/agents/shinrai/tests/test_web_research.py
Also discoverable by pytest. Producer: SHRISTYVERSE G.K (JAPAN)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import web_research as wr  # noqa: E402

_fails = 0


def check(name, fn):
    global _fails
    try:
        fn()
        print(f"  ok  {name}")
    except AssertionError as e:
        _fails += 1
        print(f"  FAIL {name}: {e}")


def fake(results):
    """Build a fake fetch_json that records the params it was called with."""
    calls = {}

    def _f(base, params):
        calls["base"] = base
        calls["params"] = params
        return {"results": results}

    _f.calls = calls
    return _f


def test_fans_across_all_categories():
    f = fake([{"url": "https://a.com/x", "title": "A", "content": "c", "engines": ["google"], "score": 1.0}])
    out = wr.deep_search("q", fetch_json=f, base_url="http://sx")
    assert out["ok"], out
    assert f.calls["params"]["categories"] == "general,news,science,it", f.calls["params"]
    assert f.calls["params"]["format"] == "json"


def test_dedup_unions_engines_and_keeps_best():
    # same canonical URL from two engines (one with utm + www + trailing slash)
    res = [
        {"url": "https://www.x.com/p/?utm_source=ddg", "title": "X", "content": "short", "engines": ["duckduckgo"], "score": 0.5},
        {"url": "https://x.com/p", "title": "X", "content": "a much longer snippet here", "engines": ["google"], "score": 0.9},
    ]
    out = wr.deep_search("q", fetch_json=fake(res), base_url="http://sx")
    assert len(out["results"]) == 1, out["results"]
    r = out["results"][0]
    assert set(r["engines"]) == {"duckduckgo", "google"}, r["engines"]
    assert "longer snippet" in r["snippet"]  # kept the longer one
    assert out["source_count"] == 1


def test_cross_engine_agreement_boost():
    # B is surfaced by 3 engines, A by 1 with a slightly higher raw score → B should win
    res = [
        {"url": "https://a.com/1", "title": "A", "content": "", "engines": ["google"], "score": 1.0},
        {"url": "https://b.com/1", "title": "B", "content": "", "engines": ["bing"], "score": 0.8},
        {"url": "https://b.com/1", "title": "B", "content": "", "engines": ["ddg"], "score": 0.8},
        {"url": "https://b.com/1", "title": "B", "content": "", "engines": ["arxiv"], "score": 0.8},
    ]
    out = wr.deep_search("q", fetch_json=fake(res), base_url="http://sx")
    assert out["results"][0]["url"] == "https://b.com/1", out["results"]
    assert len(out["results"][0]["engines"]) == 3


def test_source_diversity_penalty():
    # 3 hits from one host + 1 from another → the other host should rank above the
    # 2nd/3rd same-host hits (we want breadth across SITES)
    res = [
        {"url": "https://big.com/1", "title": "1", "content": "", "engines": ["g"], "score": 1.0},
        {"url": "https://big.com/2", "title": "2", "content": "", "engines": ["g"], "score": 0.95},
        {"url": "https://big.com/3", "title": "3", "content": "", "engines": ["g"], "score": 0.9},
        {"url": "https://small.com/1", "title": "S", "content": "", "engines": ["g"], "score": 0.7},
    ]
    out = wr.deep_search("q", fetch_json=fake(res), base_url="http://sx")
    hosts_top2 = {wr._canon_url(r["url"]).split("/")[0] for r in out["results"][:2]}
    assert "small.com" in hosts_top2, out["results"]
    assert out["source_count"] == 2


def test_filters_nonhttp_and_canonicalizes():
    res = [
        {"url": "ftp://nope", "title": "bad", "content": "", "engines": ["g"], "score": 1.0},
        {"url": "javascript:alert(1)", "title": "xss", "content": "", "engines": ["g"], "score": 1.0},
        {"url": "https://ok.com/a", "title": "ok", "content": "", "engines": ["g"], "score": 1.0},
    ]
    out = wr.deep_search("q", fetch_json=fake(res), base_url="http://sx")
    assert len(out["results"]) == 1 and out["results"][0]["url"] == "https://ok.com/a"


def test_honest_fail_unconfigured():
    os.environ.pop("SEARXNG_URL", None)
    out = wr.deep_search("q")  # no base_url, no env
    assert out["ok"] is False and out["error"] == "searxng_unconfigured" and out["results"] == []


def test_honest_fail_unreachable():
    def boom(base, params):
        raise OSError("connection refused")
    out = wr.deep_search("q", fetch_json=boom, base_url="http://sx")
    assert out["ok"] is False and out["error"] == "searxng_unreachable"


def test_sub_queries_fan_out_and_merge():
    seen = []

    def f(base, params):
        seen.append(params["q"])
        return {"results": [{"url": f"https://{params['q']}.com/x", "title": params["q"], "content": "", "engines": ["g"], "score": 1.0}]}
    out = wr.deep_search("main", sub_queries=["alt1", "alt2", "main"], fetch_json=f, base_url="http://sx")
    assert seen == ["main", "alt1", "alt2"], seen  # "main" dup dropped, order preserved
    assert out["source_count"] == 3


def test_max_results_trims():
    res = [{"url": f"https://h{i}.com/p", "title": str(i), "content": "", "engines": ["g"], "score": 1.0 - i * 0.01} for i in range(50)]
    out = wr.deep_search("q", fetch_json=fake(res), base_url="http://sx", max_results=10)
    assert len(out["results"]) == 10


for name, fn in sorted(globals().items()):
    if name.startswith("test_") and callable(fn):
        check(name, fn)
if _fails:
    print(f"\n{_fails} FAILED")
    sys.exit(1)
print("\nall web_research checks passed")
