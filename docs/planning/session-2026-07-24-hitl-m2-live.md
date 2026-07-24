---
title: Session record — HITL M2 shipped + live bring-up (2026-07-24)
tags:
  - factory
  - planning
  - hitl
  - session-log
---

# Session record — 2026-07-24 · HITL M2 shipped + full local bring-up

**Date:** 2026-07-24 · **Branch:** `feat/preset-ui-port` · **Outcome:** the
Human-in-the-Loop Factory pipeline runs **end-to-end locally** — upload/select a
drawing → extract → 5-panel review → validate → **CAD (STL) + exports**. Every
element of the [v2 design](hitl-v2-design.md) §4–§7 is now wired and live-verified.

This is a dated log of what shipped, what broke during bring-up, and how each was
fixed. Living docs ([known-issues](known-issues.md), [lessons-learned](lessons-learned.md))
carry the durable entries; this page is the day's narrative.

---

## 1. What shipped (commits, newest first)

| Commit | What |
|---|---|
| `4b5b14c` | **Local OpenSCAD STL render fallback** — 3D preview without Docker |
| `07f69f5` | **Validate generates CAD from the validated IR** (HITL §7) — the "stuck after validate" fix |
| `30bcea1` | **Always-visible Verify/Edit/Reject** on review rows (was hover-only) |
| `a78bbfc` | Repair `ShellPageBackdrop` merge breakage (orphaned JSX) |
| `9ab0d4b` | **Full cockpit redesign** — toolbar · source rail · output tabs · exports · pipeline · copilot (indigo, real data) |
| `a3ac9d8` | **5-panel review** (`FactoryReviewPanels`): Geometry · Dimensions · Document/OCR · Manufacturing · Warnings |
| `20c2f7e` | Windows-fatal `python3` subprocess + HITL export-gate bypass |
| _(prior, same programme)_ | EngineeringIR envelope + validation API (M0/M1); 69-drawing corpus; local pypdfium2 PDF render fallback |

Also merged in from teammates during the day: assistant UI work, an eval/RAG lane,
and a `main` merge (all via `feat/preset-ui-port`).

---

## 2. The HITL product, now working locally

The full loop, each stage live-verified this session:

```
drawing (upload / 14 samples / 69 customer corpus)
  → extract (Qwen3.5-9B VLM via H200 tunnel + Pipeline A)
  → EngineeringIR envelope (per-element provenance + confidence + status)
  → 5-panel review  (Verify / Edit / Reject / Validate — indigo cockpit)
  → validate  → CAD generation from the validated IR only
  → 3D STL preview + STEP/DXF/CADQuery exports (gated on validated)
```

- **69 customer drawings** selectable in the Sketch toolbar (`/corpus` endpoints →
  core-be proxy → FE picker), each run through the **real** pipeline (no golden IR).
- **Cockpit** matches the operator-mockup in the app's indigo accent, wired to real
  hooks — status pill, corpus/sample runners, source preview, output tabs, exports,
  pipeline rail, sketch copilot (`instructFactoryJob`).
- **Review panels** render the envelope: confidence + source badge + status chip per
  element, verify-all-≥90 %, per-element inline edit, and the **Validate** gate.

---

## 3. Bugs found and fixed during live bring-up

Every one of these was caught by running the stack, not by static review.

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 1 | Every job `cadquery_compile_failed: Python was not found` | `compile_verify` hard-coded `python3`; Windows has no such alias | `sys.executable` |
| 2 | STEP/DXF exportable before validation | envelope viewed-but-untouched slipped the HITL gate | persist envelope on first `engineering-ir` view when `FACTORY_HITL=1` |
| 3 | `qwen9b_vision_failed` + `ingest_failed` | H200 model + tunnel down; ingest error is a fail-soft cascade of the vision failure | restart model + tunnel; ingest already fail-soft |
| 4 | Corpus PDF `ingest_failed: All connection attempts failed` | ingest render sidecar down on a Docker-less host | local **pypdfium2** PDF→PNG fallback |
| 5 | Review rows "nothing clickable" | actions were `opacity-0 group-hover` (mockup habit) | always-visible labeled Verify/Edit/Reject |
| 6 | Pipeline dock stuck at "Reading drawing" after validate; exports gated | **validate marked data approved but never generated CAD** | `POST /validate` runs finalize on the validated projection → ready · quote_ready |
| 7 | Even after (6), job re-blocked `needs_clarify` on `dimension_mismatch` | re-verify re-litigated review flags the operator already answered | `hitl_validated`: only **un-emittable** gates block (no_entities / invalid_ir / emit_failed / emit_empty / extrude_height / synthetic_dimension); the rest are advisory |
| 8 | "3D not generating, only the script" | 3D STL needs OpenSCAD; render sidecar (Docker) down, no local binary | install OpenSCAD portable to `D:/tools`; **local STL render fallback** in the API |

---

## 4. Infrastructure lessons (the expensive ones)

- **Orphaned uvicorn socket.** `--reload` spawns a `multiprocessing` worker; killing
  the parent left the **child** serving old code on a port whose `netstat` owner was a
  dead PID. New relaunches silently failed to bind. **Rule:** on Windows, find the real
  server via the worker child's command line, kill by that PID; prefer launching the
  factory API **without `--reload`** for stable restarts.
- **SSH tunnel drops.** The H200 forward dropped repeatedly; re-established with
  `-o ServerAliveInterval=30 -o ServerAliveCountMax=3`. The model itself also stops
  (no auto-restart) — check `curl :8009/v1/models` first; relaunch the llama-server
  on the H200 before assuming a code problem.
- **`qwen9b_vision_failed` is almost always the tunnel/model**, not the pipeline.
- **Shared-machine branch drift.** Parallel work created `fix/rag-eval-and-doc-identity`
  and checked it out mid-session; factory commits briefly landed there. Resolved by
  cherry-picking the fix onto `feat/preset-ui-port`. **Rule:** `git branch --show-current`
  before committing on a shared box.

---

## 5. Local dev topology (what runs where)

| Port | Service | Notes |
|---|---|---|
| 8009 | Qwen3.5-9B VLM | on the H200, reached via SSH tunnel `-L 8009:127.0.0.1:8009` |
| 8420 | Factory API | `FACTORY_HITL=1`, `FACTORY_CORPUS_DIR`, `FACTORY_OPENSCAD_BIN`, `FACTORY_COMPILE_ENABLED=0` |
| 3001 | core-be | dev-login + `SHINRAI_FACTORY_URL=…:8420` |
| 3137 | core-fe | `NEXT_PUBLIC_SHINRAI_FACTORY_HITL=1` |

Strangler flags keep it all opt-in: `FACTORY_HITL` (API) + `NEXT_PUBLIC_SHINRAI_FACTORY_HITL`
(FE). Off by default → the autonomous behaviour is byte-identical. Full startup steps:
[RUNBOOK-MANUAL-STARTUP](../RUNBOOK-MANUAL-STARTUP.md).

### Two capabilities still need Docker (optional)
- **STEP export** — CadQuery compile sidecar (`:8422`). DXF + all scripts work without it.
- **PNG server-side preview** — the OpenSCAD sidecar's `xvfb` path; the local fallback
  produces the **STL** (the 3D viewport renders that client-side), not the PNG.

---

## 6. Design decisions locked this session

1. **Validate → CAD, human is the authority.** After a human validates every element,
   CAD is generated from the validated projection and the job is quote-ready. Deterministic
   re-verify becomes **advisory** for review flags (dimensions, hole positions, material,
   quantity); only genuinely un-emittable geometry blocks. This is the HITL §7 contract
   made real — "Validate" must always yield a result, never a silent dead-end.
2. **Fallbacks over Docker dependence for dev.** Both the PDF render (pypdfium2) and the
   STL render (local OpenSCAD) fall back in-process when their sidecars are unreachable,
   so the whole loop runs on a Docker-less workstation. Sidecars stay primary in production.
3. **Corpus runs the real pipeline.** The 69 customer drawings are *not* golden fixtures —
   selecting one exercises extraction + review + validate exactly as an upload would.

---

## 7. Remaining / next

- **bbox ↔ element highlight sync** — the envelope now carries `location` (bbox) when the
  detector reports it; the FE source-overlay highlight is not yet wired.
- **STEP local fallback** (optional) — a local CadQuery path to match the STL fallback.
- **Assistant → pipeline** — the factory Assistant is still a standalone chat; connecting
  it to the HITL pipeline (create/read/verify/validate by chat) is the next milestone.
- **R-2 labels + measured operator effort** — the audit stream (`element_events`) is the
  benchmark source once real validation sessions accrue ([validation status](validation-status-2026-07-22.md)).
