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
