---
title: M2 Factory CAD bring-up — verification report
description: >-
  Milestone 2 after Era B: Factory CAD CPU plane :8420/:8421/:8422 on laptop via
  standalone compose. Not Spark. Core uses SHINRAI_FACTORY_URL.
date: 2026-08-05
last_updated: 2026-08-06
status: complete
milestone: M2
---

# M2 Factory CAD bring-up — verification report

| Field | Value |
|---|---|
| Milestone | **M2 — Factory bring-up** |
| Status | Complete — awaiting review before M3 |
| Constraint | CPU product plane only · no Spark move · no OAD · preserve Era B |
| Authority | [multi-model-topology-audit-2026-08-05](multi-model-topology-audit-2026-08-05.md) §12 M2 |

## 1. Objective

Bring Factory API `:8420`, render `:8421`, and compile `:8422` healthy on the laptop product plane. Wire Core via `SHINRAI_FACTORY_URL`. Prove health + `/samples`.

## 2. Files changed

| File | Change |
|---|---|
| `deploy/product/docker-compose.factory-cad.yml` | Standalone Factory CAD stack (no product secrets) |
| `ops/laptop-factory-cutover-up.sh` | `--up` / `--down` / `--prove` / status; **2026-08-06:** rewrite `127.0.0.1`→`host.docker.internal` for in-container genius/OCR |
| `ops/laptop-factory-cutover-prove.ts` | Health + `/samples` prove |
| `ops/tests/laptop-factory-cad.test.mjs` | Shape gate (6 tests) |
| `ops/h200-spark-product-cutover-env.sh` | Emit `SHINRAI_FACTORY_URL=http://127.0.0.1:8420` |
| `docs/implementation/m2-factory-cad-report-2026-08-05.md` | This report |
| `docs/implementation/era-b-cutover-status-2026-08-05.md` | M2 pointer |
| `docs/implementation/multi-model-topology-audit-2026-08-05.md` | M2 status |
| `mkdocs.yml` | Nav entry |

## 3. Files intentionally untouched

| Surface | Why |
|---|---|
| Spark runtime / ABI / residency / admission | Frozen |
| Hermes / SIL / Meetings / Desktop | Out of M2 |
| Full `deploy/product/docker-compose.yml` product stack | Standalone CAD compose avoids secret deps |
| Qwen / FastLane | Remain optional-off (M1); M3 next |

## 4. Tests

```bash
node --test ops/tests/laptop-factory-cad.test.mjs
# → 6/6 pass (2026-08-06)
```

## 5. Live verification

### 2026-08-06 (re-prove + Docker genius rewrite)

```text
bash ops/laptop-factory-cutover-up.sh --up
→ FACTORY LLM → http://host.docker.internal:8910/v1
→ LAPTOP_FACTORY_CAD_PROVE_OK
→ LAPTOP_FACTORY_CAD_UP_OK
```

| Endpoint | Result |
|---|---|
| `http://127.0.0.1:8420/health` | OK — `genius_url=http://host.docker.internal:8910/v1` |
| `http://127.0.0.1:8421/health` | OK |
| `http://127.0.0.1:8422/health` | OK |
| `http://127.0.0.1:8420/samples` | OK (`sample_count=14`) |
| `npx tsx ops/laptop-factory-cutover-prove.ts` | `LAPTOP_FACTORY_CAD_PROVE_OK` |

Containers: `shinrai-factory`, `shinrai-factory-render`, `shinrai-factory-compile`.

**Bug fixed this session:** sourcing host cutover env injected `127.0.0.1:8910` into the Factory container (unreachable). Bring-up now rewrites loopback → `host.docker.internal` for Docker.

**Core BE:** not running on this laptop session (`:3001` down). Wiring is ready: Core defaults / cutover fragment use `SHINRAI_FACTORY_URL=http://127.0.0.1:8420` (`routes/factory.ts`).

### 2026-08-05 (initial)

Same health + samples prove on first bring-up.
## 6. Static analysis

- Compose active lines: no `llm-qwen9b` / `llm-qwopus` / `llm-genius` DNS
- Genius URLs → `host.docker.internal:8910` (Era B proxy)
- Vision backend default `gemma`; Qwen URLs empty
- No `SUPABASE_JWT_SECRET:?` / cloudflared required vars

## 7. Risks

| Risk | Mitigation |
|---|---|
| `:8422` clash with TRELLIS mesh window | Bring-up warns; stop mesh before CAD compile |
| Docker Desktop must be running | Script fails closed with clear message |
| Full Sketch e2e needs genius tunnel + OCR | Health/samples proven; designer/QA path is M4 |

## 8. Rollback

```bash
bash ops/laptop-factory-cutover-up.sh --down
# → LAPTOP_FACTORY_CAD_DOWN_OK
```

## 9. Architecture preservation

| Rule | Honored |
|---|---|
| Factory CAD stays product CPU | Yes |
| Not moved into Spark | Yes |
| No Spark/OAD/Hermes changes | Yes |
| Era B genius proxy for Factory LLM | Yes (`:8910`) |
| M1 Qwen/FastLane hygiene | Yes |

## 10. Integration report

| Consumer | Wiring |
|---|---|
| Core BE | `SHINRAI_FACTORY_URL=http://127.0.0.1:8420` (cutover fragment + routes default) |
| Factory → render/compile | In-compose DNS `factory-render:8421` / `factory-compile:8422` |
| Factory → Genius QA/designer | `host.docker.internal:8910` when tunnel up |
| Factory → OCR/ingest | Optional host tunnel; fail-soft if down |

## 11. Remaining work (do not start until review)

- **M3** Optional Qwen9B sidecar
- **M4** Full Factory integration (Designer→Spark e2e)
- M5+ Meetings / SIL / Desktop / Enterprise

## Operator commands

```bash
bash ops/laptop-factory-cutover-up.sh --up
npx tsx ops/laptop-factory-cutover-prove.ts
# Core host env:
export SHINRAI_FACTORY_URL=http://127.0.0.1:8420
bash ops/laptop-factory-cutover-up.sh --down   # rollback
```

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
