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
import sys
import urllib.error
import urllib.parse
import urllib.request

from shinrai_read.tools._read import fence, scan_threats
from tools.registry import registry, tool_error, tool_result

_UA = {"User-Agent": "Mozilla/5.0 (SHINRAI on-prem research)"}
_FETCH_TIMEOUT = 7  # fetches run concurrently — bound the slowest single page
_FETCH_CAP = 1_500_000
_SYNTH_TIMEOUT = 25  # synth is ~2s co-resident; this is the hang ceiling, not a budget


def _fastlane_url() -> str:
    return (os.environ.get("SHINRAI_FASTLANE_URL") or "").rstrip("/")


def _ssrf_ok(url: str) -> bool:
    """Block loopback/private/link-local hosts (defense-in-depth — these URLs come
    from public search engines, but a poisoned result must never hit internal svcs).
    Fail-closed: a host that resolves to ANY internal address is rejected outright."""
    try:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return False
        host = parts.hostname or ""
        if not host:
            return False
        # resolve + reject if ANY returned address is internal (defeats split-horizon
        # tricks where one A record is public and another is loopback).
        infos = socket.getaddrinfo(host, parts.port or None)
        if not infos:
            return False
        for _, _, _, _, sa in infos:
            ip = ipaddress.ip_address(sa[0])
            if (
                ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified
            ):
                return False
        return True
    except Exception:
        return False


class _RevalidatingRedirectHandler(urllib.request.HTTPRedirectHandler):
    """urllib auto-follows 3xx, but the original-URL SSRF check does NOT cover the
    redirect TARGET — the bypass is a public page that 302s to http://127.0.0.1:8003.
    Re-run _ssrf_ok on every hop and refuse any redirect to an internal host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _ssrf_ok(newurl):
            raise urllib.error.HTTPError(newurl, code, "blocked redirect to internal host", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# Opener that re-validates every redirect hop (the SSRF fix). A residual
# DNS-rebinding TOCTOU between getaddrinfo and connect remains a stdlib
# limitation; acceptable here (URLs originate from the loopback search engine,
# not user input) and bounded — re-validation happens immediately before each hop.
_OPENER = urllib.request.build_opener(_RevalidatingRedirectHandler)


def _fetch_page(url: str) -> str:
    if not url.startswith(("http://", "https://")) or not _ssrf_ok(url):
        return ""
    try:
        with _OPENER.open(urllib.request.Request(url, headers=_UA), timeout=_FETCH_TIMEOUT) as r:
            ct = r.headers.get("Content-Type", "")
            if "html" not in ct and "text" not in ct:
                return ""
            raw = r.read(_FETCH_CAP).decode("utf-8", "ignore")
    except Exception:
        return ""
    raw = re.sub(r"(?is)<(script|style|noscript|head)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", raw)).strip()[:2800]
    # Same vendored threat-pattern pre-scan every other read tool applies — a
    # poisoned page is UNTRUSTED data; annotate (never silently drop) so the
    # fast lane sees the warning inline with the excerpt.
    if text:
        threats = scan_threats(text)
        if threats:
            text += f" [⚠ threat-pattern pre-scan flagged: {'; '.join(threats[:3])}]"
    return text


# Web synthesis runs Qwopus in THINKING mode (founder: "the thinking should be max
# … so everything is thought in thinking and we get no hallucinations"). max_tokens
# is a CEILING, not a target — the model thinks as much as it needs then stops; a
# generous budget just guarantees it is never TRUNCATED mid-reasoning (truncation is
# what yields half-baked/hallucinated answers). Bounded by the Qwopus context window.
_SYNTH_THINKING = (os.environ.get("SHINRAI_FASTLANE_THINKING", "1") or "1") != "0"
_SYNTH_MAX_TOKENS = int(os.environ.get("SHINRAI_FASTLANE_SYNTH_MAX_TOKENS") or "32768")
_SYNTH_THINK_TIMEOUT = int(os.environ.get("SHINRAI_FASTLANE_SYNTH_TIMEOUT") or "240")


def _fastlane_synth(prompt: str) -> str:
    """Synthesis on the fast lane: Qwopus in THINKING mode (reasons over every source
    before answering → grounded, no hallucination). Requires the server's deepseek
    reasoning-format so <think> goes to reasoning_content and the answer to content."""
    base = _fastlane_url()
    body = json.dumps({
        "model": "qwopus-fast",
        "temperature": 0.3,
        "max_tokens": _SYNTH_MAX_TOKENS,  # ceiling, not target — never truncate the reasoning
        "chat_template_kwargs": {"enable_thinking": _SYNTH_THINKING},
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(f"{base}/chat/completions", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=_SYNTH_THINK_TIMEOUT) as r:
        data = json.loads(r.read() or b"{}")
    # Defensive: a non-OpenAI / 200-with-error body returns "" → clean SEARCH
    # fall-through (never surfaces a parse-error string to the agent).
    choices = data.get("choices") or []
    if not choices:
        return ""
    choice = choices[0]
    content = (choice.get("message") or {}).get("content") or ""
    # Observability: thinking-ON can exhaust max_tokens on reasoning and leave content
    # empty (finish=length). Make that distinct from a genuine no-answer so a regression
    # in the non-empty rate is visible (else it silently degrades to SEARCH mode).
    if not content and choice.get("finish_reason") == "length":
        sys.stderr.write(
            f"[web_research] fastlane synth TRUNCATED: reasoning consumed the full "
            f"max_tokens={_SYNTH_MAX_TOKENS} budget (finish=length) — empty content, "
            f"falling back to SEARCH mode. Raise the budget or disable thinking.\n"
        )
    return content


def _web_research(query: str, max_results: int = 12, **_kw) -> str:
    # IRONCLAD per-turn web gate (the 🌐 toggle's teeth): refuse fail-closed when
    # web is OFF for this run — BEFORE any SearXNG/network touch. This defeats a
    # prompt-injected "call web_research" from untrusted email/file/web content
    # that the persona instruction gate alone can't reliably stop. The flag is
    # bound per-run from the key-gated /v1/runs body (the model never controls
    # it). Overlay import is isolated → if absent, behaves as enabled (vanilla).
    try:
        from shinrai.runtime_hooks import web_disabled
        if web_disabled():
            return tool_error(
                "web access is OFF for this turn. Ask the user to enable the 🌐 Web "
                "toggle and resend — do not retry. / 今回のターンはWeb接続がオフです。"
                "🌐 Webボタンを有効にして再送するようユーザーに依頼してください。"
            )
    except Exception:
        pass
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
            res = synthesize_research(q, ds, extract_fn=_fetch_page, llm_fn=_fastlane_synth, top_k=6)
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
