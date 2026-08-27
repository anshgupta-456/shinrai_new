"""shinrai_read/toolsets.py — the READ toolset overlay (P9·4).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

SEPARATE names from the mint toolsets ON PURPOSE: the vendored merge is
``TOOLSETS.update(...)``, so sharing a name would overwrite the mint lists;
and keeping read/write toolsets distinct is what lets a constrained
(third-party-content) run carry reads WITHOUT writes.
"""

SHINRAI_READ_TOOLSETS: dict = {
    "shinrai_inbox_read": {
        "description": "SHINRAI inbox READ tools (UNTRUSTED-fenced third-party content; no write surface)",
        "tools": ["email_list", "email_search", "email_read"],
        "includes": [],
    },
    "shinrai_calendar_read": {
        "description": "SHINRAI calendar READ tools (synced events + deterministic free-slot proposals)",
        "tools": ["calendar_list", "calendar_propose"],
        "includes": [],
    },
    "shinrai_files_read": {
        "description": "SHINRAI document READ tools (list + read extracted text; UNTRUSTED-fenced, no write surface)",
        "tools": ["files_list", "file_read"],
        "includes": [],
    },
    "shinrai_web_read": {
        "description": "SHINRAI genius web search (broad multi-engine SearXNG; read-only, on-prem; pair with web_extract + [n] citations)",
        "tools": ["web_research"],
        "includes": [],
    },
}


# The read half of the E2.3 never-defer pin — see the long rationale in
# shinrai/mint_toolsets.py. The agent's EYES matter here as much as the moat's mint
# tools: a grading persona is instructed to read the rubric and the sheet before
# it grades, and E0 exists because it previously could not read at all. Hiding
# `file_read` behind a bridge would re-open that gap by a different route, and
# a grade drafted from an unread sheet is the one output in this product that
# damages a real person.
#
# DERIVED from the dict above, so a tool added there is pinned automatically.
SHINRAI_READ_NEVER_DEFER: frozenset = frozenset(
    tool
    for toolset in SHINRAI_READ_TOOLSETS.values()
    for tool in toolset.get("tools", ())
)
