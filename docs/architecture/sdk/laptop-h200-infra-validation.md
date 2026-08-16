---
title: Laptop + H200 Infrastructure Validation Report
description: >-
  Complete infrastructure validation for Era B topology (Windows laptop product plane +
  H200 Spark AI plane). Product WS must not participate. Validation / config repair only.
date: 2026-08-07
status: superseded-by-completion
# Superseded by: docs/architecture/sdk/laptop-h200-infra-completion.md (GO 2026-08-07)
authority: >-
  OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Era B cutover · Extension SDK freeze ·
  Founder Decision Packet (Plugin Runtime CLOSED)
---

# Laptop + H200 Infrastructure Validation Report

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Topology:** Windows laptop (product) + H200 `192.168.2.69` / `hcd-dept-h200` (AI)  
> **Product WS:** **MUST NOT PARTICIPATE** — verified unused from this host  
> **Plugin Runtime / Marketplace:** **CLOSED** (unchanged)

---

## GO / NO-GO (local development)

| Gate | Verdict |
|---|---|
| **Local development (Core + tunnel + Spark B1)** | **CONDITIONAL GO** |
| Full laptop product UX (FE + Desktop + Hermes + GBrain + OCR) | **NO-GO** until missing local/H200 services are up |
| End-to-end WR → SIL → Spark ToolPort on live laptop flags | **PARTIAL** — Spark+SIL up via tunnel; `SIL_INTEL_TOKEN` / Hermes / GBrain / OCR gaps remain |
| Product WS dependency | **GO (cleared)** — not used |
| Plugin Runtime | **NO-GO** (out of scope; remains closed) |

**CONDITIONAL GO meaning:** Engineers may develop Core/WR/intel against this laptop with H200 tunnel **when** Spark B1 is warm and tunnels are up. Do **not** claim full appliance parity until FE, Desktop, Hermes `:8801`, GBrain `:8210`, and Unlimited-OCR `:9010` are running.

---

## 1. Infrastructure topology

### 1.1 Component host table

| Component | Expected host | Actual host (this session) | Status |
|---|---|---|---|
| Core Backend `:3001` | Laptop | Laptop | **UP** (started; recovery restart OK) |
| Frontend `:3137` | Laptop | — | **DOWN** (not started) |
| Desktop Experience | Laptop | — | **DOWN** (process not started; flag off in live Core health) |
| Workspace Runtime | Laptop (in Core) | Laptop Core | **AVAILABLE** (WR routes; ambient/flag on during session) |
| Developer Runtime | Laptop (in Core) | — | **NOT FLAG-ON** in live Core health |
| Developer / Meeting / Factory / Brain Intelligence | Laptop (in Core) | — | **NOT FLAG-ON** in live Core health |
| Platform Integration | Laptop (in Core) | — | **NOT FLAG-ON** in live Core health |
| Hermes corporate `:8801` | Laptop | — | **DOWN** |
| GBrain `:8210` | Laptop | — | **DOWN** (`SHINRAI_BRAIN_URL` points here) |
| Spark gateway `:8900` | H200 (via tunnel) | H200 → tunnel | **UP** after B1 bringup |
| Genius OpenAI proxy `:8910` | H200 (via tunnel) | H200 → tunnel | **UP** (models 200 after bringup) |
| Genius llama upstream `:8082` | H200 | H200 | **UP** after B1 bringup |
| SIL `:8700` | H200 (via tunnel) | H200 → tunnel | **UP** (`/health` 200) |
| Embed / Rerank (Spark aliases) | H200 `:8900` | H200 | **UP** (B1 enable+flip PASS) |
| Unlimited-OCR `:9010` | H200 (via tunnel) | — | **DOWN** (MISSING on H200) |
| ASR `:8211` | H200 (via tunnel) | H200 → tunnel | **UP** |
| Ingest `:8209` | H200 (via tunnel) | H200 → tunnel | **UP** |
| Paddle `:8829` | H200 (optional) | H200 → tunnel listen | **LISTEN** (not deep-probed) |
| Qwen `:8009` | H200 optional | — | **DOWN** (optional; Era B fail-soft) |
| Product WS (any plane) | **Unused** | DNS `shristyverse-win` unresolved | **UNUSED ✓** |

### 1.2 Product WS verification

- SSH host `shristyverse-win`: **not resolved** on this laptop.  
- BE `.env`: **no** Product WS hostnames/paths; all AI URLs are `127.0.0.1` (tunnel/local).  
- Fast-lane (`SHINRAI_FASTLANE_*`): **absent** (Era B collapsed → genius).  
- No `:8003`/`:8004` Era A genius/qwopus URLs in BE `.env`.

---

## 2. Port inventory

### Laptop (after session actions)

| Port | Purpose | Status |
|---|---|---|
| 3001 | Core BE | **LISTEN** + `/health` phase `7` |
| 3137 | FE | **CLOSED** |
| 8801 | Hermes corporate | **CLOSED** |
| 8210 | GBrain | **CLOSED** |
| 8900–8910, 8700, 9010, 8211, 8209, 8829 | SSH LocalForwards | **LISTEN** (ssh PID) |

### H200 (loopback)

| Port | Purpose | Status (post B1 bringup) |
|---|---|---|
| 8900 | Spark gateway | **LISTEN** + `/health/ready` OK |
| 8910 | Genius OpenAI proxy | **LISTEN** |
| 8082 | Genius llama-server | **LISTEN** |
| 8700 | SIL | **LISTEN** + health OK |
| 8211 | ASR | **LISTEN** + health OK |
| 8209 | Ingest | **LISTEN** + health OK |
| 8829 | Paddle | **LISTEN** |
| 9010 | Unlimited-OCR | **MISSING** |
| 8009 | Qwen sidecar | **MISSING** (optional) |

Core `/health` after bringup: `spark.configured=true`, `reachable=true`, `live=true`.

---

## 3. Tunnel inventory

Script: `ops/h200-spark-laptop-tunnel.sh`  
Host: `anshgupta456ansh@192.168.2.69`

| Laptop port | Remote destination | Purpose | Health via tunnel |
|---|---|---|---|
| 8900 | H200 `127.0.0.1:8900` | Spark gateway | **200** `/health/ready` (Bearer) |
| 8910 | H200 `127.0.0.1:8910` | Genius OpenAI proxy | **200** `/v1/models` (Bearer) |
| 8700 | H200 `127.0.0.1:8700` | SIL | **200** `/health` |
| 9010 | H200 `127.0.0.1:9010` | Unlimited-OCR | **FAIL** (remote missing) |
| 8211 | H200 `127.0.0.1:8211` | ASR | **200** `/health` |
| 8209 | H200 `127.0.0.1:8209` | Ingest | **200** `/health` |
| 8829 | H200 `127.0.0.1:8829` | Paddle | Forwarded (listen) |

**Action taken:** SSH LocalForward started from laptop (PowerShell). Tunnels remain required for all AI access.

---

## 4. Environment audit

### 4.1 BE `.env` (laptop) — findings

| Check | Result |
|---|---|
| Origins | `127.0.0.1:3001` / CORS `3137` |
| Spark / embed / rerank | `127.0.0.1:8900` + `backend=spark` |
| Genius | `127.0.0.1:8910/v1` |
| OCR / ASR / ingest | Tunnel localhost ports |
| Brain | `127.0.0.1:8210` (service **not running**) |
| Hermes | `127.0.0.1:8801` (service **not running**) |
| Fast-lane | **Not set** ✓ |
| Product WS URLs | **None** ✓ |
| `SIL_BASE_URL` | **Repaired this session** → `http://127.0.0.1:8700` |
| `SIL_INTEL_TOKEN` | **Missing** — WR ToolPort/pipeline live execute will fail-closed without it |
| Intelligence / Desktop / Platform flags | **Not set** in `.env` (default OFF) |

### 4.2 Other env planes

| Plane | Status |
|---|---|
| Frontend `.env` | Example only in repo; FE not running |
| Desktop env | Not launched |
| Spark on H200 | B1 bringup OK; token file `~/.shinrai/spark-dev-tokens.txt` |
| Product WS `product.env` | **Not used** |

---

## 5. Execution path proof

Normative path (code + SoR):

```text
Developer Runtime / Desktop
  → Core Workspace Runtime
  → Pipeline
  → Recipe Runtime
  → Tool Runtime
  → ToolPort
  → SIL (:8700 via tunnel)
  → Spark (:8900 via tunnel)
```

Evidence:

| Layer | Proof |
|---|---|
| No Spark bypass from FE | Public inventory: Spark tokens never returned; Core proxies |
| ToolPort → SIL only | Unit: `ToolPort plan is sil_delegated only; direct mint forbidden` **PASS** |
| Recipe execute needs SIL | Unit: fail-closed when SIL unset **PASS**; happy path with SIL **PASS** |
| Boot recovery no auto-resume | Unit: sticky cancel + boot recovery fails without auto-resume **PASS** |
| Live Core → Spark | `/health` `spark.live=true` after tunnel + B1 |
| Live Core → SIL | `SIL_BASE_URL` tunnel `/health` 200 |

**Gap:** Full live Pipeline invoke with `SIL_INTEL_TOKEN` + Hermes agent turn not exercised this session.

---

## 6. Product intelligence / smoke regression

| Suite | Result |
|---|---|
| TypeScript `tsc --noEmit` | **PASS** (exit 0 with workspace suite) |
| Workspace unit tests | **180 pass / 0 fail** |
| Dev Runtime Wave 2 smoke | **OK** |
| Dev Intelligence Wave 4 smoke | **OK** |
| Meeting Intelligence B smoke | **OK** |
| Factory Intelligence C smoke | **OK** |
| Brain Intelligence D smoke | **OK** |
| Platform Integration 6.5 smoke | **OK** (health overall `degraded` under hermetic flags — expected) |
| Platform Validation 6.6 smoke | **OK** |
| Extension SDK Phase 7 smoke | **OK** (`plugin_runtime: false`) |
| `npm run test:workspace` | **exit 0** |

Desktop FE browser smoke: **NOT RUN** (FE down).

---

## 7. Recovery summary

| Action | Result |
|---|---|
| Spark B1 bringup on H200 | **OK** (`B1 BRINGUP OK`; embed/rerank/genius flipped) |
| Core BE kill + restart | **OK** — listens `:3001`; `spark.live=true` again |
| Spark independent of Core restart | **OK** — `/health/ready` still 200 |
| Auto inference resume on Core boot | **Not observed**; WR recovery doctrine covered by unit tests |
| Unlimited-OCR restart | **NOT DONE** — service absent |

---

## 8. Security summary

| Control | Status |
|---|---|
| JWT / moat secrets present locally | Present in BE `.env` (not printed) |
| Tenant isolation (tests) | **PASS** (workspace / multi-user suites) |
| Developer sandbox (reject git push) | **PASS** (smoke) |
| Meeting/Factory/Brain ns fences | **PASS** (hermetic smokes) |
| Spark Bearer required | **PASS** (401 without token; 200 with) |
| Plugin Runtime | **OFF / forbidden** |
| Product WS | **Unused** |

---

## 9. Performance summary (spot)

| Metric | Value |
|---|---|
| Spark B1 enable+flip + live embed/rerank/generate | Completed in bringup script (PASS) |
| Core `/health` Spark probe latency | ~tens of ms when live |
| Full `test:workspace` wall | ~117 s this host |

No formal multi-user load test on live laptop FE.

---

## 10. Anything still pointing to Product WS

**None found** in BE `.env` or this host’s DNS for `shristyverse-win`.

---

## 11. Anything still broken / incomplete

1. **Unlimited-OCR `:9010` down** on H200 — meetings/doc OCR via product URL will fail.  
2. **GBrain `:8210` not running** on laptop — brain HTTP plane incomplete.  
3. **Hermes `:8801` not running** — agent chat path incomplete.  
4. **Frontend `:3137` / Desktop app not started**.  
5. **`SIL_INTEL_TOKEN` missing** in BE `.env` — live SIL intel calls fail-closed.  
6. **Intelligence / Desktop / Platform flags** not in `.env` (default OFF on cold boot unless ambient env leaks).  
7. **Qwen `:8009` optional** — OFF (acceptable under Era B fail-soft).  
8. SSH config file absent on laptop — tunnels started ad hoc (should be documented/scripted for operators).

---

## 12. Recommended fixes (config / ops only)

1. Keep tunnel up: `bash ops/h200-spark-laptop-tunnel.sh` (or the PowerShell equivalent used this session).  
2. After H200 reboot: `bash ops/h200-spark-b1-bringup.sh` then genius proxy if needed.  
3. Bring Unlimited-OCR on H200 `:9010` (existing OCR bringup path).  
4. Add to laptop BE `.env` (values from SIL home / operator secret store):  
   - `SIL_INTEL_TOKEN=…`  
   - Explicit flags as needed: `SHINRAI_DEV_RUNTIME=1`, `SHINRAI_DEV_INTELLIGENCE=1`, intel/platform flags, `SHINRAI_DESKTOP_EXPERIENCE=1`  
5. Start GBrain on `:8210` and Hermes on `:8801` for full agent/RAG path.  
6. Start FE on `:3137` for UI validation.  
7. Avoid inheriting ambient test env into long-lived BE — set flags only via `.env`.

---

## 13. Session actions taken (repair / prove)

| Action | Result |
|---|---|
| Appended `SIL_BASE_URL=http://127.0.0.1:8700` to BE `.env` | Done |
| Started H200 SSH tunnels from laptop | Done |
| Ran `h200-spark-b1-bringup.sh` on H200 | **B1 BRINGUP OK** |
| Started / restarted Core BE `:3001` | Done |
| Ran `tsc` + `npm run test:workspace` | **PASS** |
| Confirmed Product WS unused | Done |

**Not implemented:** Plugin Runtime, Marketplace, architecture redesign, new product features.

---

## 14. STOP

Infrastructure validation report is **COMPLETE**.

Plugin Runtime remains **CLOSED**.  
Marketplace remains **CLOSED**.  
Product WS remains **out of topology**.
