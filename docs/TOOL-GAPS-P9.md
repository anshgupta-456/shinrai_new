# TOOL GAPS — hermes-agent × odysseus mined against SHINRAI (2026-06-11)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Source: full tool-catalog recon (hermes 64 registered tools · odysseus 65 assistant
> tools + 17 scheduled actions) vs our 10 mint-only write tools. **We ship ZERO agent
> read tools today** — personas mint writes but cannot list/search anything themselves.
> Ranked by user value; writes stay mint-only forever (the moat).

## Ranked gap list (top → next slices)
1. **Email read/triage** (odysseus `list_emails/read_email/bulk_email` + `check_email_urgency`/
   `draft_email_replies` poll→mint actions) → P9·4 tasks 1–6. MUST ship WITH the
   injection-hardening bundle (constrained toolset on third-party content, url_safety,
   tirith pre-scan) — never before it.
2. **Calendar read/propose** (odysseus `manage_calendar` list lane) → P9·4 `calendar_list`,
   `calendar_propose`. The calendar persona cannot see the week it edits.
3. **Clarify** (hermes `clarify` + gateway) → P9·2 task 1: structured mid-run questions
   ("Rubric A or B?", "敬語 or casual?") as SSE chips in the dock.
4. **Delegate** (hermes `delegate_task` + `thread_context` fix) → P9·2 task 2: batch
   grading (one child per submission), parallel exam drafting.
5. **A2A session messaging** (odysseus `send_to_session` / hermes `send_message` mirror) →
   P9·2 task 3: triage→calendar handoffs with the ns assertion (never crosses Edu⟂Corp).
   ✅ 2026-06-11: roster AWARENESS shipped (AGENT MESH block in all 6 personas);
   the mirror substrate is the remaining piece.
6. **Doc suggest/edit loop** (odysseus `suggest_document` accept/reject bubbles) →
   minutes/exam review UX (post-P9·3).
7. **Notes/tasks** (odysseus `manage_notes`/`manage_tasks`) → assistant routines (P9·5,
   poll→mint re-expression).
8. **Vision/video analyze** (hermes) → files/meetings via the 26B mmproj (eval-gated).
9. **tool_search progressive disclosure** (hermes) → P9·2 task 5; schema diet is a
   correctness fix for the 26B (P8·5 exams variance).
10. **Deterministic intent router** (odysseus `action_intents.py` regex promotion) —
    cheap pre-LLM router pattern for dock suggestions.

## Explicit non-adoptions
- `terminal`/`process`/`bash`/`python` exec tools: never tenant-facing (on-prem ops only).
- Model-ops tools (download/serve/HF): ops scripts own this (`ws-llm-switch.sh`).
- Browser/computer-use toolsets: post-GA, zero-egress gate first.
- SIA-style self-rewrite of weights/scaffolding: REJECTED (locked, the wipe's failure mode).
