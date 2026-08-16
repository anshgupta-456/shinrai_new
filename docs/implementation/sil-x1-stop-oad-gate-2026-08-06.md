---
title: SIL-X.1 STOP — Founder OAD required (Workspace Agent Runtime)
description: >-
  Implementation halt. The requested Workspace Agent Runtime exceeds
  blueprint SIL-X.1 and requires Founder OAD(s). No code changed.
date: 2026-08-06
status: stop-oad-gate
---

# SIL-X.1 STOP — Founder OAD required (2026-08-06)

| Field | Value |
|---|---|
| Request | Implement Workspace Agent Runtime (sessions, planner, tools, `/workspace/*` APIs, multi-recipe chains) as “SIL-X.1” |
| Authority | [sil-expansion-programme-blueprint](sil-expansion-programme-blueprint-2026-08-06.md) §1–§15 · [sil-x0-warm-live](sil-x0-warm-live-2026-08-06.md) · [era-b-complete audit](era-b-complete-consistency-audit-2026-08-06.md) |
| Code changes | **None** |
| Verdict | **STOP — do not implement until Founder OAD(s) signed** |

---

## 1. Why this is a STOP (not a delay)

Your own instruction: *“If any part of this implementation requires a Founder OAD according to the blueprint, STOP and report it instead of implementing it.”*

The design of record defines **SIL-X.1** narrowly. The requested Workspace Agent Runtime is a **different, larger programme** that the blueprint either:

- forbids as a new runtime binary, or  
- gates behind **new OAD(s)**.

Implementing it now would be invent-work outside the uploaded blueprint.

---

## 2. What blueprint SIL-X.1 actually is

| Source | SIL-X.1 scope |
|---|---|
| Blueprint “Next coding milestone” | **Founder-signed OAD + first expansion recipe** (meetings **or** factory QA bridge) — *not* a new runtime |
| Blueprint rollout §1 | X.0 warm strangler → **X.1 first OAD recipe/matrix row** → gradual expansion |
| Completion audit §10 | OAD for first expansion slice — **design-only until OAD signed** |
| SIL-X.0 report “Next” | Founder OAD + first expansion recipe **or** Core→SIL **recipe-pin seam** |

**Not in SIL-X.1:** a new Workspace Agent Runtime package, `/workspace/*` API surface, multi-recipe sequential orchestrator, checkpoint/restore agent sessions as a second control plane.

---

## 3. Conflicts with blueprint §§13–15 / expansion rules

| Requested item | Blueprint rule | Gate |
|---|---|---|
| New “Workspace Agent Runtime” binary/layer | §13: Cursor-style agent = map to existing `agent.tool_loop_v1` + Core SSE + FE — **“not a new runtime binary”** | **OAD required** to supersede §13 (or reject as invent-work) |
| Claude Code–style workspace (fs/git/terminal/browser) | §14: internal forge/kaizen via desktop MCP + ToolPort — **not tenant product default**; shell/git widen risks ApprovalActionKind | **OAD + product-boundary decision** |
| Multi-step sequential recipes as a new orchestrator | §2/§4: new intelligence = static recipe + matrix + **OAD**; §15 multi-agent = **New OAD** | **OAD required** |
| New `/workspace/open|run|pause|…` APIs | §1: SIL/Core APIs **“extend only via OAD”** | **OAD required** |
| “Workspace Planner” selecting recipes / binding tools | §3: planner frozen; any dynamic plan = **new OAD**; no free-form planner | **OAD if beyond static SIL plan/** |
| Second session/checkpoint store above SIL | §12 Desktop already owns RunStore/Memory; §9 MemoryPort only — second system forbidden without OAD that defines ownership vs desktop | **OAD required** (or must be thin Core façade over existing ports — still needs signed scope) |

---

## 4. What already exists (do not rebuild)

These already cover orchestration-above-Spark without a new runtime:

| Concern | Existing owner |
|---|---|
| Recipe DAG / planner / exec | SIL `plan/` · `exec/` · static recipes |
| Tool allowlist / mint-only | SIL ToolPort · Core moat land |
| Memory | SIL MemoryPort · desktop RunStore (P5/P6) |
| SSE events | SIL + Core ShinraiEvent bus |
| Interrupt / cancel | SIL `POST .../cancel` · Core stop paths |
| Chat strangler | Core `silStrangler` · SIL-X.0 proven `owner=sil` |
| MCP broker | Desktop Stage 9 / Core — **closed** |

Building a parallel Workspace Runtime that re-owns these is the exact risk §13 names: *“bypass moat/strangler.”*

---

## 5. Allowed SIL-X.1 paths (after Founder chooses)

### Path A — Blueprint SIL-X.1 (recommended default)

1. Founder signs **OAD-SIL-X-1** picking **one** expansion recipe:  
   - `meeting.minutes_v1` / `meeting.actions_v1`, **or**  
   - `factory.qa_v1` bridge  
2. Implement: static recipe YAML + capability + handler + Core matrix row + hermetic + soft live.  
3. **No** new runtime, **no** `/workspace/*`, **no** multi-LLM, **no** free-form DAG.

### Path B — Recipe-pin seam (from SIL-X.0 finding)

Small additive fix: Core passes the strangler-selected `recipe_id` into SIL so intent cannot override matrix (e.g. Core says `chat.simple`, SIL today may run `agent.tool_loop_v1`).

| Needs OAD? | Arguably **no** if scoped as contract fix (matrix fidelity) with no new recipe/API surface — but Founder should still **explicitly approve** the seam as SIL-X.1b so it is not invent-work by stealth. |

### Path C — Supersede §13 (Workspace Agent Runtime programme)

If Founder wants the full Cursor/Claude-Code-style Workspace Runtime as specified in this request:

1. Sign **OAD-SIL-X-WR** (or rename programme) that **explicitly supersedes** blueprint §13 “not a new runtime binary.”  
2. Define: process boundary (Core package vs new sidecar), ownership vs Desktop RunStore/Memory/MCP, API list, multi-recipe sequencing model (static chains only), Edu⟂Corp walls, moat non-bypass tests.  
3. Only then implement.

**Until Path C is signed, implementing the requested runtime is forbidden.**

---

## 6. OAD checklist for Founder (minimum)

If approving Path C, OAD must answer:

1. Where does the runtime live? (Core module vs new process vs desktop-only)  
2. How does it relate to closed Desktop Stages 0–12 (RunStore, MCP broker, orchestrator)?  
3. Is `/workspace/*` Core-auth product API or internal-only?  
4. Multi-recipe chains: static chain IDs only? Who authors chains?  
5. Tool surface: which ToolPort handlers for product tenants vs forge-only?  
6. Does any tool imply widening `ApprovalActionKind`? (**Must be no**, or separate moat OAD.)  
7. Recipe pin: does Core force `recipe_id` on SIL?  
8. Explicit non-goals: free-form DAG, multi-LLM, Spark edits, second memory DB.

---

## 7. Deliverables status (this turn)

| # | Deliverable | Status |
|---|---|---|
| 1–15 | Architecture summary through remaining roadmap | **N/A — STOP before implementation** |
| Code / tests / verification | **Not started** | |
| Files added/modified | **None** | |

---

## 8. Recommendation

1. **Do not start coding** the Workspace Agent Runtime under the name SIL-X.1.  
2. Founder picks **Path A**, **Path B**, or signs **Path C OAD**.  
3. If the goal is “move toward Cursor-style UX” without OAD: follow §13 — FE/UX polish + interrupt/stop on **existing** `agent.tool_loop_v1` + ShinraiEvent SSE (no new runtime). That is a **FE/product slice**, not SIL-X.1 as written in the blueprint.

```text
STOP — Founder OAD required.
No Workspace Agent Runtime implementation this turn.
SIL-X.0 remains the last completed coding milestone.
```
