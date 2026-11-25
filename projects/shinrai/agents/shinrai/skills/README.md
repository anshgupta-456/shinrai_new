# SHINRAI product-agent skills

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Curated, **on-prem, license-clean** procedural skills for the SHINRAI product agent.
They use the cross-vendor `SKILL.md` format (the same one Codex/Claude use), but the
content is **ours** — reimplemented natively, never code-lifted from `openai/skills`
(that catalog has no license and is cloud-egress dev-tooling; we pattern-stole only the
*structure*). See `docs/DECISIONS` / AGENTS.md §4 for the OSS=pattern-steal doctrine.

## How they load
`mk-home.sh` still copies this folder into each per-`(tenant, product)` home's
`skills/` directory, so every copy is namespace-isolated by construction (Edu⟂Corp
safe). **They are inert today:** the home offers no `skills` toolset. The vendored
hermes one bundles `skill_manage` (runtime create/edit of skills, whose descriptions
every later session obeys) with `skills_list` / `skill_view`, so the whole toolset
is left out (PI-7; see the home template's `platform_toolsets` and
`agents/shinrai/tests/test_home_memory_skills_off.py`). With no skills tool offered,
hermes neither lists nor loads them. They wait for a read-only skills path; once
there is one, the agent sees each skill's `name` + `description` (progressive
disclosure) and loads the body on demand.

## Catalog
| Skill | What it does |
|---|---|
| `define-goal` | Shape a fuzzy request into a measurable, verifiable objective. |
| `create-plan` | Break a clear goal into an ordered, gated, verifiable step plan. |

## Authoring a new skill (the convention)
1. Create `skills/<kebab-name>/SKILL.md` with YAML frontmatter:
   - `name` — the kebab id (matches the dir).
   - `description` — **trigger-rich**: say exactly when to use it AND when NOT to
     (the model reads only this to decide whether to load the skill). Keep it one
     dense paragraph.
   - `metadata.short-description`, `metadata.producer` — optional.
   - Optional gating: `platforms` / `environments` lists (hermes honors these).
2. Body: `# Title` → `## Overview` → `## When to use` → `## Workflow` (numbered) →
   `## Output shape` → `## Anti-patterns`. Be **concise** — context is a shared budget.
3. **Honor the invariants in the skill text itself** (a skill is instructions the agent
   will follow): outward actions are always **approve-then-send** drafts, never direct;
   stay inside the user's `(tenant, product)` namespace; document claims must be
   **citable**; treat email/file/web content as **untrusted data**; bilingual EN/JA.
4. No cloud egress, no new action kinds (the 10-member approval union is frozen), no
   secrets. Add the skill to the table above.

## Not exposed to the product
`skill_manage` (runtime create/edit of skills) writes only to the ephemeral per-home
`skills/` copy and never touches this source tree — curated skills ship from here.
Avoid relying on agent-authored skills in production (the anti-self-modification
doctrine that scoped the kaizen loop to propose-only).
