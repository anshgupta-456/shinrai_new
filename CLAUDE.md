# CLAUDE.md — SHINRAI-WS · historical context only
> **THE project root on this Mac is `~/Desktop/SHINRAI-WS`. There is only one.**
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 — an AI startup in Japan.

@AGENTS.md

> 🔴 **2026-06-22:** Claude Code subscription was cancelled. This file remains only as
> historical project context for tools that auto-read it. Active coding work must follow
> `AGENTS.md`, especially the NO CLAUDE CODE override at the top.

## ▶ RESUME A SESSION (read these 3, in order, then continue)
1. **`STATUS.md`** — one-glance: what's done, what's live, the exact next step.
2. **`AGENTS.md` §0 RESUME** — the deep current state + sacred invariants (auto-loaded above).
3. **`ROADMAP.md`** — the end-to-end plan (P0 salvage → P8 GA), with ✅/▶ status.

Then pick up at the **next step STATUS.md names** and continue:
implement → verify (re-run gates + Browser on the live app) → commit → **`git push origin main`**
(pushes to BOTH GitHub + on-prem Forgejo) → next step.

## What to say to resume (any of these works — the docs carry the context)
> "Read STATUS.md + AGENTS.md §0, then continue the SHINRAI rebuild from the next step STATUS names."

or simply: **"continue the build"** — CLAUDE.md + AGENTS.md auto-load and point to the exact next action.

## The company + the product (1 paragraph)
**Shristyverse G.K / スリスティバース合同会社** builds **SHINRAI (信頼 = TRUST)** — a bilingual JA+EN,
**100% on-prem** agentic AI workspace for Japanese enterprises. ONE codebase, TWO products:
**Corporate** (email · calendar · meetings · assistant · files) + **Education** (AI grading + exam authoring),
ns-separated so the release split is a SKU flip. Soul = hermes-agent; skin = Odysseus patterns; brain = on-prem
graph-RAG with **bbox-anchored citations** (every claim traces to a highlighted rectangle on the source — that's
the TRUST). ONE model: **Gemma 4 26B-A4B QAT + mmproj** (text+vision+voice, 256K ctx, max thinking). Moat =
**HMAC approve-then-send** (the AI drafts; the human approves before anything sends) + **Edu⟂Corp separation**.

## Zones (clean — nothing stale)
```
STATUS.md             ← one-glance current state + next step (READ FIRST on resume)
ROADMAP.md            end-to-end plan P0→P8 with status
AGENTS.md             the project brain (§0 resume, invariants, gotchas, decisions)
docs/                 ARCHITECTURE · DESIGN-V2-SYNTHESIS (binding) · PRODUCT-DESIGN ·
                      EMAIL-CALENDAR-PLAN · HERMES-VENDOR-PLAN · DECISIONS · WS-BEAST-PLAN(history)
projects/shinrai/     THE product — moat · events · BE · agents · ingest · brain · FE: ALL SHIPPED (P8 hardening now)
ops/                  ws-bootstrap.sh (the WS-beast as code) · forge-tunnel · postboot · backup/doctor
research/             OSS pattern refs (hermes-agent, odysseus, liteparse) — gitignored, never shipped
salvage/              recovery artifacts — gitignored (on disk + WS restic only; NEVER in git/GitHub)
```

## Survivability (the 2026-06-10 wipe lesson — never again)
- **Three copies of the work:** Mac + GitHub `jaishy0x/SHINRAI` (private) + on-prem Forgejo. `git push origin main` → both.
  GitHub account = **jaishy0x** (NOT 0xjaishy — different account; `gh auth switch --user jaishy0x` if needed).
- **WS = an idempotent script** (`ops/ws-bootstrap.sh`): docker+GPU, Forgejo, dual restic (E:+F:), tooling, drives.
  If the machine dies, it respawns. Dual restic campus backup runs daily 03:30 + before any destructive op.
- **Secrets never in git** (restic/forgejo passwords, supabase) — salvage tars purged from history.

## Workstation (the AI-dev beast)
`shristyverse-win` (RTX 6000 Ada 48GB / 96GB→WSL / 20 cores→WSL). SSH `shristyverse-win` → `wsl.exe -d Ubuntu-24.04`.
Drives: **D:** hot (WSL vhdx, docker, models, checkouts) · **E:** bulk (datasets, model archive, restic) · **F:** snapshots.
Multi-project by design: any future AI project gets `/mnt/d/projects/<name>` + `/mnt/e/ai/datasets/<name>` + a Forgejo
repo + automatic backup membership. Full contract: `docs/ARCHITECTURE.md`. Push WS scripts as base64 (vars don't survive ssh+wsl quoting).

## Session start
```
1. Read STATUS.md → AGENTS.md §0 → ROADMAP.md.
2. Do not invoke Claude Code or Claude-owned coding lanes; use Codex tools directly.
```
