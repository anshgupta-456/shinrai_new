---
title: Laptop + H200 Infrastructure Completion Report
description: >-
  Remaining local development services brought online on Windows laptop + H200
  tunnels. Product WS unused. Plugin Runtime / Marketplace unchanged (CLOSED).
date: 2026-08-07
status: infra-complete
authority: >-
  OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Era B cutover · Extension SDK freeze ·
  Founder Decision Packet (Plugin Runtime CLOSED)
supersedes: docs/architecture/sdk/laptop-h200-infra-validation.md (CONDITIONAL GO)
---

# Laptop + H200 Infrastructure Completion Report

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Topology:** Windows laptop (product plane) + H200 `192.168.2.69` (AI plane via SSH LocalForward)  
> **Product WS:** **UNUSED** ✓  
> **Plugin Runtime / Marketplace:** **CLOSED** (not implemented; out of scope)

---

## Final verdict

| Gate | Verdict |
|---|---|
| **Local + H200 development environment** | **GO** |
| Frontend `:3137` | **GO** |
| Desktop Experience (Electron + gates) | **GO** |
| Hermes corporate `:8801` | **GO** |
| GBrain `:8210` | **GO** |
| Unlimited-OCR `:9010` | **GO** |
| All required tunnels | **GO** (`:8220` N/A — Era B) |
| `SIL_INTEL_TOKEN` configured | **GO** |
| Live SIL → Spark (`POST /intel/v1/runs`) | **GO** (`status=completed`, `recipe_id=chat.simple`) |
| Full `tsc` + `test:workspace` regression | **GO** (exit 0) |
| Product WS unused | **GO** |
| Plugin Runtime | **NO-GO** (intentionally closed) |

**GO meaning:** Local engineers may develop Core / WR / Desktop / intel against this laptop with H200 tunnels warm. Do **not** open Plugin Runtime or Marketplace from this report.

---

## 1. Running services

| Service | Port | Host | Health | Notes |
|---|---|---|---|---|
| Core Backend | 3001 | Laptop | 200 · phase `7` | All WR/intel/platform/SDK flags **ON** |
| Frontend | 3137 | Laptop | 200 (`/`, `/login`) | Proxies to Core `:3001` |
| Desktop Experience | Electron | Laptop | Process live | `gate` + `gate:electron` + `gate:electron-attach` GREEN |
| Hermes Runtime | 8801 | Laptop | 200 | Genius base_url → `127.0.0.1:8910/v1`; `/v1/models` 200 |
| GBrain | 8210 | Laptop | 200 | Embed/rerank via Spark tunnel; `POST /search` 200 |
| Unlimited-OCR | 9010 | H200→tunnel | 200 · `model_loaded=true` | `SIL_PRODUCT_OCR_URL` / `SHINRAI_UNLIMITED_OCR_URL` set |
| SIL | 8700 | H200→tunnel | 200 | Live intel run completed |
| Spark | 8900 | H200→tunnel | TCP OPEN · Core `spark.live=true` | Unauth HTTP 401 expected |
| Genius | 8910 | H200→tunnel | TCP OPEN | Unauth HTTP 401 expected |
| ASR | 8211 | H200→tunnel | 200 | |
| Ingest | 8209 | H200→tunnel | 200 | |
| Paddle | 8829 | H200→tunnel | TCP OPEN | Optional |

### Stopped / N/A

| Service | Port | Status | Reason |
|---|---|---|---|
| Standalone embed | 8220 | **CLOSED** | Era B: embed is Spark `:8900` — **expected**, not a defect |
| Product WS plane | — | **UNUSED** | Host unresolved / no BE URLs |
| Plugin Runtime | — | **CLOSED** | Founder decision; out of scope |
| Marketplace | — | **CLOSED** | Out of scope |

---

## 2. Tunnel status

| Port | Role | Status |
|---|---|---|
| 8900 | Spark | **healthy** (OPEN + Core spark live) |
| 8910 | Genius | **healthy** (OPEN) |
| 8700 | SIL | **healthy** |
| 8210 | GBrain | **healthy** (laptop listen, not tunnel) |
| 8209 | Ingest | **healthy** |
| 8211 | ASR | **healthy** |
| 8220 | Legacy embed | **N/A** (Era B) |
| 8829 | Paddle | **healthy** (listen) |
| 9010 | OCR | **healthy** |
| 8801 | Hermes | **healthy** |

---

## 3. Environment audit (redacted)

Configured on laptop Core `BE/.env` (names only for secrets):

- `SHINRAI_SPARK_URL=http://127.0.0.1:8900` · `SHINRAI_SPARK_TOKEN=<set>`
- `SHINRAI_GENIUS_URL` / `SHINRAI_BE_GENIUS_URL=http://127.0.0.1:8910/v1` · `SHINRAI_GENIUS_API_KEY=<set>`
- `SIL_BASE_URL=http://127.0.0.1:8700` · `SIL_INTEL_TOKEN=<set>`
- `SHINRAI_UNLIMITED_OCR_URL=http://127.0.0.1:9010` · `SIL_PRODUCT_OCR_URL=…/v1/parse`
- `SHINRAI_BRAIN_URL=http://127.0.0.1:8210`
- `SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:8801` · key `<set>`
- Feature flags (local bring-up):  
  `SHINRAI_WORKSPACE_RUNTIME=1` · `SHINRAI_DEV_RUNTIME=1` · `SHINRAI_DEV_INTELLIGENCE=1` ·  
  `SHINRAI_DESKTOP_EXPERIENCE=1` · `SHINRAI_MEETING_INTELLIGENCE=1` · `SHINRAI_FACTORY_INTELLIGENCE=1` ·  
  `SHINRAI_BRAIN_INTELLIGENCE=1` · `SHINRAI_PLATFORM_INTEGRATION=1` · `SHINRAI_PLATFORM_VALIDATION=1` ·  
  `SHINRAI_EXTENSION_SDK=1`
- **Absent:** Product WS hosts · FastLane · Era A `:8003`/`:8004`

Hermes corporate home: genius `base_url` updated `8003` → `8910` for Era B tunnel.

Core `/health` after restart: all listed flags `true`; `spark.live=true`.

---

## 4. Task results

### Task 1 — Frontend

- `http://127.0.0.1:3137/` → 200  
- `/login` → 200  
- Core `/auth/session` → 401 without credentials (expected; Core reachable)  
- FE rewrite/proxy target → Core `:3001`

### Task 2 — Desktop Experience

- `desktop/experience`: `npm test` **21/21**; `npm run gate` **GREEN**  
- `desktop/shell`: `npm run gate` **22/22**; `gate:electron` **OK**; `gate:electron-attach` **OK** (Hermes mock dock + SSE)  
- Interactive Electron started (`SHINRAI_DESKTOP_EXPERIENCE=1`, `SHINRAI_SHELL_SHOW=1`) — processes live

### Task 3 — Hermes

- `/health` → ok (`hermes-agent` 0.16.0)  
- `/v1/models` with API key → 200  
- Bound to genius tunnel `:8910`

### Task 4 — GBrain

- `/health` → ok · embed/rerank configured  
- `POST /search` → 200 (`dense_used=true`)  
- `POST /memory/recall` · `/memory/list` → 200  
- OpenAPI exposes search + memory + index routes

### Task 5 — OCR

- `/health` → `{"status":"healthy","model_loaded":true}`  
- BE OCR URLs point at tunnel `:9010`

### Task 6 — `SIL_INTEL_TOKEN` + path

- Token present in Core `.env`  
- Live: `POST http://127.0.0.1:8700/intel/v1/runs` → **200**  
  `{"ok":true,"status":"completed","recipe_id":"chat.simple","intent":"chat"}`  
- Core WR/intel routes mounted (unauth → **401**, not 404):  
  `/agent/workspace` · `/agent/dev/capabilities` · `/agent/meeting-intel/recipes` ·  
  `/agent/factory-intel/recipes` · `/agent/brain-intel/recipes` · `/agent/sdk/v1/status` ·  
  `/agent/platform/flags`

Path proven at the SIL↔Spark seam and Core flag/mount layer:

```text
Core (flags ON) → WR/Dev/Intel mounts → (auth) Pipeline/Recipe/Tool/ToolPort
                 → SIL /intel/v1/runs → Spark (H200)
```

Full authenticated Desktop→Core JWT end-user turn was not required for infra GO; hermetic WR/intel smokes cover Core orchestration.

### Task 7 — Tunnels

All required ports **healthy** except `:8220` (**N/A** Era B).

### Task 8 — Regression

| Check | Result |
|---|---|
| `npm run typecheck` (BE) | **PASS** |
| `npm run test:workspace` | **PASS** (exit 0) — WR, Dev Runtime, Desktop Experience, Meeting/Factory/Brain Intel, Platform Integration/Validation, Extension SDK unit+smoke |
| Desktop experience + shell + electron gates | **PASS** |

### Task 9 — End-to-end validation

| Path | Evidence |
|---|---|
| Dev / WR / Pipeline / Recipe / Tool (hermetic) | `test:workspace` green |
| Meeting / Factory / Brain Intelligence (hermetic) | programme smokes OK; live routes mounted (401) |
| Brain → GBrain | GBrain search/memory health OK |
| SIL → Spark | Live intel run `completed` / `chat.simple` |

### Task 10 — This report

Delivered herein.

---

## 5. Remaining issues (non-blocking)

1. **FE interactive login** — not proven with a real operator password in this session; unauth session semantics confirm Core reachability only.  
2. **GBrain `POST /memory/remember`** returned 422 on a minimal probe body — recall/list/search OK; schema needs a fixture payload for write smoke (not an infra outage).  
3. **`:8220` closed** — expected under Era B (Spark embed).  
4. **Hermes** previously failed when PowerShell `$home` was assigned (read-only); use `$hermesHome` / `HERMES_HOME`. May need restart after laptop sleep.  
5. **Core** must be started via `npm.cmd` on Windows (`Start-Process npm` fails).  
6. Next.js may warn about a wrong workspace root if a parent `package-lock.json` exists; FE still Ready.

---

## 6. Explicit non-goals (STOP)

- ❌ Plugin Runtime  
- ❌ Marketplace  
- ❌ Workspace Runtime redesign / code changes  
- ❌ Product WS usage  
- ❌ New product functionality  

---

## 7. Success checklist

- [x] Frontend running  
- [x] Desktop running  
- [x] Hermes running  
- [x] GBrain running  
- [x] OCR running  
- [x] All tunnels healthy (`:8220` N/A)  
- [x] `SIL_INTEL_TOKEN` configured  
- [x] Full regression green  
- [x] Product WS completely unused  

**FINAL: GO** for local + H200 development infrastructure.
