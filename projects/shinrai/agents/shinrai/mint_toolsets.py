"""shinrai/mint_toolsets.py — the SHINRAI mint toolset overlay (P4·5).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Named `mint_toolsets` (not `toolsets`) so a bare `import toolsets` can only
mean hermes — see education-known-issues E-016. Reachable as `shinrai.mint_toolsets`.

Declares the shinrai_* toolsets composed into shinrai_god. Every write tool in
them is MINT-ONLY: its sole effect is an HMAC `approval_draft` via the moat
signer — the side effect physically cannot occur in the agent process (hermes
hooks are fail-open, so the moat is architectural, never a hook). Landing
happens solely in Core's verified POST /agent/approve.

Merged into hermes TOOLSETS by the vendored hook at the end of
agents/hermes/toolsets.py (see VENDOR.md). Which toolsets a persona actually
gets remains config/persona-driven per product (Edu⟂Corp: grading/exams never
enter a corporate home's allow-list and vice versa).
"""

SHINRAI_TOOLSETS: dict = {
    "shinrai_inbox": {
        "description": "SHINRAI email drafting (mint-only; human approves before send)",
        "tools": ["email_send_reply_draft", "email_send_new_draft"],
        "includes": [],
    },
    "shinrai_calendar": {
        "description": "SHINRAI calendar + tasks drafting (mint-only)",
        "tools": ["calendar_create_event", "calendar_update_event", "task_create", "task_update"],
        "includes": [],
    },
    "shinrai_meetings": {
        "description": "SHINRAI meeting minutes write-back drafting (mint-only)",
        "tools": ["meeting_minutes_writeback"],
        "includes": [],
    },
    "shinrai_files": {
        "description": "SHINRAI tenant-vault document writes (mint-only)",
        "tools": ["vault_put"],
        "includes": [],
    },
    "shinrai_brain": {
        # Populated at last (E0.3). `brain_search` is REGISTERED in the
        # shinrai_read package — reads never live in this AST-walled mint
        # package — but it belongs to this long-declared read-only toolset,
        # which every product's home already carries. Listing it here is what
        # turns that placeholder into a real capability.
        "description": "SHINRAI knowledge brain (read-only RAG; hybrid retrieval with cited excerpts)",
        "tools": ["brain_search"],
        "includes": [],
    },
    "shinrai_grading": {
        "description": "SHINRAI Education grading commits (mint-only; Education ONLY)",
        "tools": ["grading_commit"],
        "includes": [],
    },
    "shinrai_exams": {
        "description": "SHINRAI Education exam publication (mint-only; Education ONLY)",
        "tools": ["exam_publish"],
        "includes": [],
    },
    "shinrai_mesh": {
        "description": "SHINRAI agent mesh (P9·2): visible cross-page handover with context (same-ns only)",
        "tools": ["agent_handover"],
        "includes": [],
    },
    "shinrai_god": {
        "description": "Every SHINRAI toolset (product gating still applies via persona/config)",
        "tools": [],
        "includes": [
            "shinrai_inbox", "shinrai_calendar", "shinrai_meetings",
            "shinrai_files", "shinrai_brain", "shinrai_grading", "shinrai_exams",
            "shinrai_mesh",
        ],
    },
}


# ── Never-defer pin (E2.3, the schema diet) ─────────────────────────────────
#
# hermes ships progressive tool disclosure (tools/tool_search.py): once the
# deferrable tool schemas exceed a share of the context window, they are pulled
# out of the model-visible array and replaced by three bridge tools
# (tool_search / tool_describe / tool_call), to be rediscovered on demand.
#
# It is ON in `auto` mode for every SHINRAI home right now — model_tools.py
# calls assemble_tool_defs() on every assembly — and it does not fire only
# because our schemas are still under the threshold.
#
# That is a LANDMINE, because of who is deferrable here. hermes never defers its
# own core tools (toolsets._HERMES_CORE_TOOLS), and every generic platform tool
# a SHINRAI home enables — clarify, delegate_task, memory, todo, session_search,
# skills_*, web_search — is already in that list. The deferrable set in a SHINRAI
# home is therefore EXACTLY the SHINRAI tools: the moat's mint tools and the
# agent's eyes. When P9·4/5 add tools and the threshold is crossed, the first
# thing to be hidden behind a bridge would be `exam_publish` and `grading_commit`.
#
# We do not want that, for three reasons, in ascending order of seriousness:
#   1. It makes the publish path LONGER on the exact model whose tool-call
#      variance E2.3 exists to reduce — search, then describe, then transcribe
#      the schema into tool_call's `arguments`.
#   2. That transcription step is a fresh chance to drop a field, which is
#      precisely the defect that shipped as E-R01 (`exam_publish` landing with
#      no title and zero questions).
#   3. Every Education persona instructs "publish ONLY via exam_publish". A
#      persona naming a tool the model cannot see is how a model ends up
#      claiming a draft it never minted — the P4·5b incident.
#
# So SHINRAI tools are pinned as never-deferrable. This is not a workaround for
# tool_search; it is the same rule tool_search already applies to hermes's own
# core tools, applied to ours. Progressive disclosure remains available for any
# genuine MCP/plugin tool a future deployment adds — those are what it is for.
#
# DERIVED, never hand-listed: a tool added to a toolset above is pinned by
# construction, so this cannot drift out of sync the way a second list would.
SHINRAI_NEVER_DEFER: frozenset = frozenset(
    tool
    for toolset in SHINRAI_TOOLSETS.values()
    for tool in toolset.get("tools", ())
)
