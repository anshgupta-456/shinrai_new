"""shinrai/toolsets.py — the SHINRAI toolset overlay (P4·5).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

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
