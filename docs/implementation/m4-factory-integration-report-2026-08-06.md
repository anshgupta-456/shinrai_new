---
title: M4 Factory integration — verification report
description: >-
  Programme Milestone 4: Factory CAD integration matrix + sample IR→STEP e2e.
  Designer/QA→Genius→Spark remain tunnel-dependent. Fast-lane stays collapsed
  (audit gate — no wiring). No Spark/OAD changes.
date: 2026-08-06
status: complete
milestone: M4
---

# M4 Factory integration — verification report

| Field | Value |
|---|---|
| Milestone | **M4 — Factory Integration** (programme) |
| Status | Complete — awaiting review before M5 |
| Constraint | No Spark mods · no OAD · FastLane stays collapsed · Qwen optional |
| Authority | User programme M4 · [multi-model-topology-audit](multi-model-topology-audit-2026-08-05.md) · matrix |

> **Note on numbering:** The architecture audit §12 “M4” is the **fast-lane founder gate** (decision only). This deliverable is the **programme M4 Factory Integration**. Fast-lane remains collapsed; see §11.

## 1. Objective

Fully wire and prove Factory with product-plane consumers:

```text
Designer / QA  →  Factory API  →  render :8421 / compile :8422  →  STEP/DXF
                     ↓
              Genius :8910 (when warm) → Spark genius
                     ↓
              OCR / PixelRAG / Qwen (optional fail-soft)
                     ↓
              Core /agent/factory/* proxy (when Core up)
```

Sample path uses **ground-truth IR** (no VLM) so CAD e2e is independent of tunnel state.

## 2. Files changed

| File | Change |
|---|---|
| `ops/laptop-factory-integration-prove.ts` | **New** wiring matrix + sample job→STEP prove |
| `ops/laptop-factory-integration-up.sh` | **New** ensure CAD up + status matrix + prove |
| `ops/tests/laptop-factory-integration.test.mjs` | **New** shape gate |
| `docs/implementation/m4-factory-integration-report-2026-08-06.md` | This report |
| `docs/implementation/era-b-cutover-status-2026-08-05.md` | M4 pointer |
| `docs/implementation/multi-model-topology-audit-2026-08-05.md` | Programme M4 status |
| `mkdocs.yml` | Nav entry |

**Intentionally reused:** M2 Factory CAD stack, M3 Qwen sidecar lifecycle, Core `routes/factory.ts`, cutover env Factory LLM URLs.

## 3. Files intentionally untouched

| Surface | Why |
|---|---|
| Spark runtime / ABI / residency / admission | Frozen |
| Fast-lane / `max_llm_residents` | Audit gate — no re-enable without founder choice |
| Hermes chat loop | Not on CAD spine; bring-up remains separate |
| SIL / Meetings / Desktop | Later milestones |

## 4. Tests

```bash
node --test ops/tests/laptop-factory-integration.test.mjs
```

## 5. Live verification (2026-08-06)

### Sample CAD e2e (required)

```text
POST http://127.0.0.1:8420/samples/ja_plate_t10/job
→ status=ready · step_available=true · dxf_available=true
→ readiness=quote_ready · volume≈40000 mm³
→ render_job_id + compile_job_id set
```

### Integration prove

```bash
npx tsx ops/laptop-factory-integration-prove.ts
# → LAPTOP_FACTORY_INTEGRATION_PROVE_OK
```

| Probe | Result |
|---|---|
| factory-api / render / compile | **OK** (required) |
| sample-job-create / ready / STEP | **OK** (required) |
| genius :8910 | DEGRADED (tunnel down this session) |
| Spark :8900 | DEGRADED |
| OCR :9010 | DEGRADED |
| Qwen :8009 | DEGRADED (M3 optional-off) |
| Core :3001 | DEGRADED — proxy contract verified in source |

## 6. Integration map (as wired)

| Link | Implementation | Status |
|---|---|---|
| Core → Factory | `SHINRAI_FACTORY_URL` → `routes/factory.ts` | Wired; live when Core up |
| Factory → Render/Compile | compose DNS `:8421`/`:8422` | **Live proven** |
| Factory → Genius (Designer/QA) | `FACTORY_*_URL` → `:8910` | Env wired; needs tunnel |
| Genius → Spark | OpenAI proxy → genius engine | Era B cutover (when H200 up) |
| Factory → OCR | `FACTORY_UNLIMITED_OCR_URL` | Fail-soft |
| Factory → Qwen | M3 enable flag | Optional fail-soft |
| Factory → Spark embed | Not direct — GBrain uses Spark | Separate plane |
| Hermes → Factory | Product tools / cases via Core | Out of CAD sample spine |

## 7. Static analysis

- Prove script fails hard only on CAD plane + sample STEP
- Inference tunnels are soft (DEGRADED), matching Era B optional warm
- Core route shape asserts `/factory/samples` + job proxy

## 8. Risks

| Risk | Mitigation |
|---|---|
| Operator expects Designer chat without `:8910` | Document DEGRADED; sample path still green |
| Upload sketches need OCR/Pipeline A | Separate from sample IR e2e; warm OCR tunnel |
| Core down → no `/agent/factory` browser path | Start Core with cutover env |

## 9. Rollback

```bash
# No new long-lived services beyond M2 Factory CAD
bash ops/laptop-factory-cutover-up.sh --down   # if tearing CAD plane
# Remove prove scripts only if abandoning M4 docs
```

## 10. Architecture preservation

| Rule | Honored |
|---|---|
| Factory CAD on product CPU | Yes |
| Not moved into Spark | Yes |
| No Spark/OAD changes | Yes |
| Fast-lane collapsed | Yes |
| Qwen optional | Yes |

## 11. Fast-lane founder gate (audit §12 M4 — decision only)

| Path | Meaning | Action this milestone |
|---|---|---|
| **A — Keep collapsed** (default) | Era B / B1 law | **Selected** — no `SHINRAI_FASTLANE_URL` |
| B — Product-exception sidecar | Non-Spark Qwopus | Needs founder written exception |
| C — New OAD | Spark `max_llm_residents>1` | Forbidden under current rules |

No FastLane code enabled.

## 12. Remaining work (do not start until review)

- **M5** Meetings pipeline (programme) — **done** (2026-08-06); see [m5-meetings-pipeline-report](m5-meetings-pipeline-report-2026-08-06.md)
- **M6** SIL cutover wiring (programme) — **done** (2026-08-06); see [m6-sil-cutover-wiring-report](m6-sil-cutover-wiring-report-2026-08-06.md)
- Warm H200 tunnels for live Designer/QA + OCR upload e2e
- Core live proxy prove when `:3001` up
- Optional live `SIL_ORCHESTRATOR=1` when `:8700` warm

## Operator commands

```bash
bash ops/laptop-factory-integration-up.sh --up
npx tsx ops/laptop-factory-integration-prove.ts
# Optional warm inference:
#   bash ops/h200-laptop-cutover-up.sh
#   bash ops/laptop-qwen9b-sidecar.sh --enable-env && --wire-factory
```

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
