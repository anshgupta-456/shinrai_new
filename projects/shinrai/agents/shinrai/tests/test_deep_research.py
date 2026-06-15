"""Unit tests for the DEEP research multi-hop reflect loop (zero deps — fakes).
Run: python3 projects/shinrai/agents/shinrai/tests/test_deep_research.py
Also discoverable by pytest. Producer: SHRISTYVERSE G.K (JAPAN).

The loop's value is the orchestration (plan→search→read→reflect→re-search→synth);
every LLM/IO dep is injected, so we drive it with fakes and assert: it iterates,
re-searches the reflected gaps, dedups sources across hops, caps at max_hops,
stops early when reflect says "done", fails soft, and returns a cited answer.
"""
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


def _fake_search_factory():
    """Returns a deep_search_fn that yields a fresh URL per call (to test dedup)
    and records the queries it was asked."""
    calls = {"n": 0, "queries": []}

    def search(head, sub_queries=None, max_results=12):
        calls["n"] += 1
        calls["queries"].append((head, tuple(sub_queries or [])))
        i = calls["n"]
        return {
            "ok": True,
            "results": [
                {"url": f"https://ex.com/a{i}", "title": f"src A{i}"},
                {"url": f"https://ex.com/b{i}", "title": f"src B{i}"},
                # a repeat URL across hops — must be deduped
                {"url": "https://ex.com/dupe", "title": "dupe"},
            ],
            "source_count": 3,
        }

    return search, calls


def test_two_hop_loop_reflects_and_researches_gaps():
    search, calls = _fake_search_factory()
    reflect_calls = {"n": 0}

    def reflect(query, summaries):
        reflect_calls["n"] += 1
        # first reflection finds a gap → triggers a 2nd hop; loop is capped at 2 anyway
        return ["the missing angle"] if reflect_calls["n"] == 1 else []

    res = wr.deep_research(
        "broad question",
        deep_search_fn=search,
        extract_fn=lambda url: f"text of {url}",
        synth_fn=lambda prompt: "Synthesized answer [1] [2]",
        plan_fn=lambda q: ["sub one", "sub two"],
        reflect_fn=reflect,
        max_hops=2,
    )
    assert res["ok"] is True, res
    assert res["hops"] == 2, f"expected 2 hops, got {res['hops']}"
    assert calls["n"] == 2, f"expected 2 searches, got {calls['n']}"
    # hop 2 must have searched the REFLECTED gap, not the original plan
    assert calls["queries"][1][0] == "the missing angle", calls["queries"]
    assert res["citations"], "expected mapped citations from [1][2]"


def test_stops_early_when_reflect_says_done():
    search, calls = _fake_search_factory()
    res = wr.deep_research(
        "q",
        deep_search_fn=search,
        extract_fn=lambda url: "text",
        synth_fn=lambda p: "ans [1]",
        plan_fn=lambda q: [],
        reflect_fn=lambda q, s: [],  # done after hop 1
        max_hops=3,
    )
    assert res["hops"] == 1, f"should stop after 1 hop when reflect is empty, got {res['hops']}"
    assert calls["n"] == 1


def test_dedup_urls_across_hops():
    search, _ = _fake_search_factory()
    res = wr.deep_research(
        "q",
        deep_search_fn=search,
        extract_fn=lambda url: f"body {url}",
        synth_fn=lambda p: "ans",
        plan_fn=lambda q: ["a"],
        reflect_fn=lambda q, s: ["b"],
        max_hops=2,
    )
    # /dupe appears in both hops but must be counted once
    assert res["source_count"] == 5, f"expected 5 unique urls (2+2+1 dupe), got {res['source_count']}"


def test_no_content_fails_soft():
    res = wr.deep_research(
        "q",
        deep_search_fn=lambda *a, **k: {"ok": False, "results": []},
        extract_fn=lambda url: "",
        synth_fn=lambda p: "should not be called",
        plan_fn=lambda q: [],
        reflect_fn=lambda q, s: [],
        max_hops=2,
    )
    assert res["ok"] is False and res["error"] == "no_content", res


def test_plan_and_reflect_failures_dont_crash():
    search, _ = _fake_search_factory()

    def boom(*a, **k):
        raise RuntimeError("llm down")

    res = wr.deep_research(
        "q",
        deep_search_fn=search,
        extract_fn=lambda url: "text",
        synth_fn=lambda p: "ans [1]",
        plan_fn=boom,       # planning blows up → falls back to [query]
        reflect_fn=boom,    # reflection blows up → loop stops gracefully
        max_hops=2,
    )
    assert res["ok"] is True, res
    assert res["hops"] >= 1


def test_synth_failure_returns_error_not_crash():
    search, _ = _fake_search_factory()

    def boom(prompt):
        raise RuntimeError("genius timeout")

    res = wr.deep_research(
        "q",
        deep_search_fn=search,
        extract_fn=lambda url: "text",
        synth_fn=boom,
        plan_fn=lambda q: [],
        reflect_fn=lambda q, s: [],
        max_hops=1,
    )
    assert res["ok"] is False and "synthesis_failed" in res["error"], res


def test_time_budget_cuts_hops_but_synthesizes_partial():
    """A hard wall-clock budget must stop opening new hops once out of time, yet
    still synthesize whatever evidence was gathered (partial-results, never a stall)."""
    search, calls = _fake_search_factory()
    ticks = {"n": 0}

    def clock():  # first call = loop start (t0); every later call = past the budget
        ticks["n"] += 1
        return 0.0 if ticks["n"] == 1 else 100.0

    res = wr.deep_research(
        "q",
        deep_search_fn=search,
        extract_fn=lambda url: f"text {url}",
        synth_fn=lambda p: "partial answer [1]",
        plan_fn=lambda q: ["sub"],
        reflect_fn=lambda q, s: ["gap"],  # WOULD trigger a 2nd hop — the budget cuts it
        max_hops=3,
        budget_s=30.0,
        _clock=clock,
    )
    assert res["ok"] is True, res
    assert res["hops"] == 1, f"budget should cut to 1 hop, got {res['hops']}"
    assert calls["n"] == 1, f"only 1 search under budget, got {calls['n']}"
    assert res["citations"], "partial evidence must still be synthesized + cited"


def test_no_budget_is_backward_compatible():
    """budget_s=None (the default) must preserve the original multi-hop behavior."""
    search, calls = _fake_search_factory()
    res = wr.deep_research(
        "q",
        deep_search_fn=search,
        extract_fn=lambda url: "t",
        synth_fn=lambda p: "ans [1]",
        plan_fn=lambda q: [],
        reflect_fn=lambda q, s: ["gap"],
        max_hops=2,
    )
    assert res["hops"] == 2 and calls["n"] == 2, res


if __name__ == "__main__":
    print("test_deep_research:")
    check("two-hop loop reflects + researches gaps", test_two_hop_loop_reflects_and_researches_gaps)
    check("stops early when reflect says done", test_stops_early_when_reflect_says_done)
    check("dedup urls across hops", test_dedup_urls_across_hops)
    check("no content → fails soft", test_no_content_fails_soft)
    check("plan/reflect failures don't crash", test_plan_and_reflect_failures_dont_crash)
    check("synth failure → error, not crash", test_synth_failure_returns_error_not_crash)
    check("time budget cuts hops + synthesizes partial", test_time_budget_cuts_hops_but_synthesizes_partial)
    check("no budget = backward compatible", test_no_budget_is_backward_compatible)
    print("FAILED" if _fails else "ALL PASS")
    raise SystemExit(1 if _fails else 0)
