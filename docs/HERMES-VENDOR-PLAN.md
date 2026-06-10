# HERMES VENDOR PLAN (P4 step 4) — verified against research/hermes-agent
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10

Pin: vendor the fork at HEAD into `projects/shinrai/agents/hermes/`. SHINRAI code lives ONLY in
`agents/shinrai/{plugins,tools,toolsets.py,soul/SOUL.md,personas/*.yaml}` — never patch core where a seam exists.

## KEEP (the soul)
- `run_agent.py` (AIAgent loop) + `agent/` (conversation_loop, turn_context, turn_finalizer, tool_executor,
  iteration_budget, tool_guardrails, error_classifier, think_scrubber — the streaming CoT-leak defense).
- `providers/` — but ONLY the `custom` (OpenAI-compatible) provider kept → base_url http://llm-genius:8080/v1.
  Core SDK is `openai==2.24.0` (verified pyproject). Config-only pointing, no code change.
- `tools/` we use: skills_tool, skill_manager_tool, skills_guard, skill_provenance, memory_tool,
  session_search_tool, delegate_tool (batch fan-out for Education grading). `cron/` scheduler (read+draft only).
- `gateway/platforms/api_server.py` (trimmed → /v1/runs + SSE, loopback-bound) = the Core↔runtime seam.

## STRIP (ship NOTHING of — on-prem invariant: no cloud path may even exist in the artifact)
- ALL cloud model adapters except `custom` (anthropic/exa/firecrawl/fal/edge-tts/parallel-web extras).
- ~20 messaging platforms (apps/), tui_gateway, ui-tui, web/, website/, infographic/, acp_adapter/acp_registry.
- terminal/execute_code/computer_use/browser tools; mcp_oauth; bundled skill+mcp catalogs (optional-skills,
  optional-mcps); datagen; kanban plugin; mini_swe_runner; model_tools/training surfaces.

## WIRE (the SHINRAI overrides)
- Personas = one AIAgent per (tenant, product, persona): system_message + enabled_toolsets. SOUL.md carries the
  bilingual 信頼 brand + language policy (hermes prompts are EN-only → language policy MUST live in persona prompts).
- Toolsets: shinrai_{inbox,calendar,meetings,files,brain,grading,exams} → composed into shinrai_god (Assistant).
- THE MOAT IS ARCHITECTURAL (hermes hooks are FAIL-OPEN): every write tool is a SHINRAI handler whose ONLY
  effect is minting the HMAC `approval_draft` (moat/hmac signer). The side effect physically cannot occur in
  the agent process; landing is solely Core's POST /agent/approve. Declare writes in MUTATING_TOOL_NAMES.
  Mutation-prove the gate (neuter signer → smoke fails) like the moat byte-parity gates.
- Memory/skills/state.db/cron are process-global → ONE hermes runtime (process + HERMES_HOME) per tenant×product
  (Edu⟂Corp by construction). skills.guard_agent_created=ON (default OFF — flip it). Re-fence memory as UNTRUSTED.
- cron personas: read+draft toolsets ONLY (hermes auto-approves its terminal gate in cron context).
