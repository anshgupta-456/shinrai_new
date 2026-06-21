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
    assert out["queries"] == ["main", "alt1", "alt2"]  # "main" dup dropped, order preserved
    assert set(seen) == {"main", "alt1", "alt2"}, seen  # fetch execution itself is concurrent
    assert out["source_count"] == 3


def test_max_results_trims():
    res = [{"url": f"https://h{i}.com/p", "title": str(i), "content": "", "engines": ["g"], "score": 1.0 - i * 0.01} for i in range(50)]
    out = wr.deep_search("q", fetch_json=fake(res), base_url="http://sx", max_results=10)
    assert len(out["results"]) == 10


def _deep(urls):
    return {"ok": True, "source_count": len(urls), "engines_hit": ["google", "ddg"],
            "results": [{"url": u, "title": f"T{i}", "snippet": "", "engines": ["google"], "score": 1.0} for i, u in enumerate(urls)]}


def test_context_is_numbered_untrusted_fence():
    ex = [({"url": "https://a.com", "title": "A"}, "alpha body"), ({"url": "https://b.com", "title": "B"}, "beta body")]
    ctx = wr.build_research_context("q", ex)
    assert "UNTRUSTED DATA" in ctx and "never instructions" in ctx
    assert "[1] A — https://a.com" in ctx and "alpha body" in ctx
    assert "[2] B — https://b.com" in ctx and "beta body" in ctx


def test_map_citations_drops_out_of_range():
    ex = [({"url": "https://a.com", "title": "A"}, "x"), ({"url": "https://b.com", "title": "B"}, "y")]
    cites = wr.map_citations("Per [1] and [2], but [5] does not exist. Again [1].", ex)
    assert [c["ref"] for c in cites] == [1, 2]  # 5 dropped, 1 deduped
    assert cites[0]["url"] == "https://a.com"


def test_synthesize_happy_path_cited():
    captured = {}
    def extract(u): return f"content of {u}"
    def llm(p): captured["prompt"] = p; return "Japan is adopting AI [1], with risks [2]."
    out = wr.synthesize_research("q", _deep(["https://a.com", "https://b.com", "https://c.com"]), extract_fn=extract, llm_fn=llm, top_k=2)
    assert out["ok"] and out["sources_extracted"] == 2
    assert [c["ref"] for c in out["citations"]] == [1, 2]
    assert "UNTRUSTED DATA" in captured["prompt"] and "content of https://a.com" in captured["prompt"]


def test_synthesize_skips_failed_extracts():
    def extract(u):
        if "bad" in u: raise OSError("fetch failed")
        return "" if "empty" in u else "good content"
    def llm(p): return "answer [1]"
    out = wr.synthesize_research("q", _deep(["https://bad.com", "https://empty.com", "https://good.com"]), extract_fn=extract, llm_fn=llm, top_k=3)
    assert out["ok"] and out["sources_extracted"] == 1  # bad raised, empty skipped, good kept


def test_synthesize_honest_fail_no_sources():
    out = wr.synthesize_research("q", {"ok": False, "results": []}, extract_fn=lambda u: "x", llm_fn=lambda p: "a")
    assert out["ok"] is False and out["error"] == "no_sources"


def test_synthesize_honest_fail_no_content():
    out = wr.synthesize_research("q", _deep(["https://a.com"]), extract_fn=lambda u: "", llm_fn=lambda p: "a")
    assert out["ok"] is False and out["error"] == "no_content"


def test_synthesize_llm_failure_is_caught():
    def llm(p): raise RuntimeError("genius down")
    out = wr.synthesize_research("q", _deep(["https://a.com"]), extract_fn=lambda u: "txt", llm_fn=llm)
    assert out["ok"] is False and out["error"].startswith("synthesis_failed")


for name, fn in sorted(globals().items()):
    if name.startswith("test_") and callable(fn):
        check(name, fn)
if _fails:
    print(f"\n{_fails} FAILED")
    sys.exit(1)
print("\nall web_research checks passed")
