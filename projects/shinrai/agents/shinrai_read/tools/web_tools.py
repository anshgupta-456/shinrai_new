"""web_tools — web_research (READ-only genius web search).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A READ tool (no write surface — drafting/sending stays mint-only): fans ONE
query across the self-hosted SearXNG's general/news/science/it engines (~100
upstream sources), dedups by canonical URL, and ranks by relevance × cross-engine
agreement ÷ per-host penalty so the top hits span many SITES. Returns ranked
sources; the agent then web_extract's the most relevant URLs and cites [n]
(the on-prem genius writes the answer — zero cloud, invariant #4).

100% on-prem: the only outbound is the user's query to the loopback SearXNG
(SEARXNG_URL), which proxies the public engines. Returned titles/snippets are
third-party text → fenced UNTRUSTED, like every other read tool.
"""
from shinrai_read.tools._read import fence
from tools.registry import registry, tool_error, tool_result


def _web_research(query: str, max_results: int = 12, **_kw) -> str:
    q = str(query or "").strip()
    if not q:
        return tool_error("query is required")
    try:
        from shinrai.web_research import deep_search
        out = deep_search(q[:500], max_results=max(3, min(int(max_results or 12), 30)))
    except Exception as e:  # noqa: BLE001 — surface a clean tool error, never crash the turn
        return tool_error(f"web_research failed: {e}")
    if not out.get("ok"):
        return tool_error(
            f"web search unavailable ({out.get('error', 'unknown')}). SearXNG may be down."
        )
    results = [
        {
            "title": fence(r.get("title", ""), cap=200),
            "url": r.get("url", ""),  # url is structural (the agent passes it to web_extract); not free-text
            "snippet": fence(r.get("snippet", ""), cap=400),
            "engines": r.get("engines", []),
            "score": r.get("score", 0),
        }
        for r in out.get("results", [])
    ]
    return tool_result({
        "results": results,
        "source_count": out.get("source_count", 0),
        "engines_hit": out.get("engines_hit", []),
        "next_step": (
            "These are ranked across many sites. To ANSWER: web_extract the 3-6 most "
            "relevant URLs, then write a grounded answer citing each source inline as [n]. "
            "Say what the sources do NOT cover rather than guessing."
        ),
    })


registry.register(
    name="web_research",
    toolset="shinrai_web_read",
    schema={
        "name": "web_research",
        "description": (
            "Genius broad web search: fans your query across ~100 engines/sites "
            "(general, news, science, IT) via the on-prem SearXNG and returns the "
            "most relevant sources, ranked by cross-engine agreement and source "
            "diversity. Use for current events, external facts, or research the "
            "knowledge base can't answer. After this, web_extract the top URLs and "
            "cite [n]. 100% on-prem; no tenant data leaves the box.\n"
            "Web全体（〜100エンジン）を横断する高度な検索。出典をweb_extractで読み、[n]で引用してください。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query (natural language)."},
                "max_results": {
                    "type": "integer",
                    "description": "How many ranked sources to return (default 12, max 30).",
                },
            },
            "required": ["query"],
        },
    },
    handler=lambda args, **kw: _web_research(args.get("query", ""), args.get("max_results", 12)),
    emoji="🔎",
)
