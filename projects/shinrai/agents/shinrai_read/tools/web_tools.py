"""web_tools — web_research (READ-only genius web search + fast-lane synthesis).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A READ tool (no write surface — drafting/sending stays mint-only). Two modes:
  • RESEARCH (default, when SHINRAI_FASTLANE_URL is set): fan the query across
    SearXNG's ~100 engines, fetch the top sources, and SYNTHESIZE a [n]-cited
    answer on the FAST LANE (Qwopus, thinking-off → ~seconds, not the 26B's ~140s).
    The agent gets a finished, grounded answer it can relay/refine.
  • SEARCH (fallback, no fast-lane): return ranked sources for the agent to
    web_extract + synthesize itself.

Fast-lane = the founder's NO-TIERS reversal for low-stakes synthesis (DECISIONS).
100% on-prem: query → loopback SearXNG; synthesis → loopback Qwopus; page fetches
are SSRF-guarded (public engine URLs only — block loopback/private hosts). No
tenant data egresses. Returned text is fenced UNTRUSTED like every read tool.
"""
import ipaddress
import json
import os
import re
import socket
import urllib.parse
import urllib.request

from shinrai_read.tools._read import fence
from tools.registry import registry, tool_error, tool_result

_UA = {"User-Agent": "Mozilla/5.0 (SHINRAI on-prem research)"}
_FETCH_TIMEOUT = 10
_FETCH_CAP = 1_500_000


def _fastlane_url() -> str:
    return (os.environ.get("SHINRAI_FASTLANE_URL") or "").rstrip("/")


def _ssrf_ok(url: str) -> bool:
    """Block loopback/private/link-local hosts (defense-in-depth — these URLs come
    from public search engines, but a poisoned result must never hit internal svcs)."""
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
        if not host:
            return False
        # resolve + reject any private/loopback/link-local/reserved address
        for fam, _, _, _, sa in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(sa[0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
        return True
    except Exception:
        return False


def _fetch_page(url: str) -> str:
    if not url.startswith(("http://", "https://")) or not _ssrf_ok(url):
        return ""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=_FETCH_TIMEOUT) as r:
            ct = r.headers.get("Content-Type", "")
            if "html" not in ct and "text" not in ct:
                return ""
            raw = r.read(_FETCH_CAP).decode("utf-8", "ignore")
    except Exception:
        return ""
    raw = re.sub(r"(?is)<(script|style|noscript|head)[^>]*>.*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", raw)).strip()[:2800]


def _fastlane_synth(prompt: str) -> str:
    """Synthesis on the fast lane: Qwopus with thinking OFF (speed > deliberation
    for grounding-into-a-cited-answer — fixes the 26B's ~140s)."""
    base = _fastlane_url()
    body = json.dumps({
        "model": "qwopus-fast",
        "temperature": 0.3,
        "max_tokens": 1200,
        "chat_template_kwargs": {"enable_thinking": False},  # off → fast + non-empty
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(f"{base}/chat/completions", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())["choices"][0]["message"].get("content") or ""


def _web_research(query: str, max_results: int = 12, **_kw) -> str:
    q = str(query or "").strip()
    if not q:
        return tool_error("query is required")
    try:
        from shinrai.web_research import deep_search, synthesize_research
        ds = deep_search(q[:500], max_results=max(3, min(int(max_results or 12), 30)))
    except Exception as e:  # noqa: BLE001
        return tool_error(f"web_research failed: {e}")
    if not ds.get("ok"):
        return tool_error(f"web search unavailable ({ds.get('error', 'unknown')}). SearXNG may be down.")

    # FAST-LANE RESEARCH: synthesize a cited answer on Qwopus (~seconds).
    if _fastlane_url():
        try:
            res = synthesize_research(q, ds, extract_fn=_fetch_page, llm_fn=_fastlane_synth, top_k=5)
        except Exception as e:  # noqa: BLE001 — fall back to sources, never crash the turn
            res = {"ok": False, "error": str(e)}
        if res.get("ok") and (res.get("answer") or "").strip():
            return tool_result({
                "mode": "research",
                "answer": fence(res["answer"], cap=6000),
                "citations": res.get("citations", []),  # [{ref,url,title}] — structural
                "source_count": ds.get("source_count", 0),
                "engines_hit": ds.get("engines_hit", []),
                "note": "Fast-lane cited research answer. Present it; the [n] map to citations[].",
            })
        # fall through to SEARCH mode if synthesis failed/empty

    # SEARCH mode: ranked sources for the agent to web_extract + synthesize.
    results = [
        {
            "title": fence(r.get("title", ""), cap=200),
            "url": r.get("url", ""),
            "snippet": fence(r.get("snippet", ""), cap=400),
            "engines": r.get("engines", []),
            "score": r.get("score", 0),
        }
        for r in ds.get("results", [])
    ]
    return tool_result({
        "mode": "search",
        "results": results,
        "source_count": ds.get("source_count", 0),
        "engines_hit": ds.get("engines_hit", []),
        "next_step": "web_extract the 3-6 most relevant URLs, then answer citing each as [n]; say what's not covered.",
    })


registry.register(
    name="web_research",
    toolset="shinrai_web_read",
    schema={
        "name": "web_research",
        "description": (
            "Genius web research: fans your query across ~100 engines/sites "
            "(general, news, science, IT) via the on-prem SearXNG, reads the top "
            "sources, and returns a [n]-cited answer (synthesized on the fast lane "
            "in seconds). Use for current events, external facts, or anything the "
            "knowledge base can't answer. If it returns mode=search instead of an "
            "answer, web_extract the top URLs and cite [n] yourself. 100% on-prem.\n"
            "Web全体（〜100エンジン）を横断し、出典付き[n]の回答を高速生成します。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The research query (natural language)."},
                "max_results": {"type": "integer", "description": "Sources to consider (default 12, max 30)."},
            },
            "required": ["query"],
        },
    },
    handler=lambda args, **kw: _web_research(args.get("query", ""), args.get("max_results", 12)),
    emoji="🔎",
)
