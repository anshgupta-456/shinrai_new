---
title: M3 Optional Qwen9B sidecar — verification report
description: >-
  Milestone 3 after Era B: optional non-Spark Qwen3.5-9B sidecar lifecycle,
  env enable/disable, Factory wire, fail-soft when absent. No Spark changes.
date: 2026-08-06
status: complete
milestone: M3
---

# M3 Optional Qwen9B sidecar — verification report

| Field | Value |
|---|---|
| Milestone | **M3 — Optional Qwen9B sidecar** |
| Status | Complete — awaiting review before M4 |
| Constraint | Not Spark-resident · separate lifecycle · fail-soft when down · no OAD |
| Authority | [multi-model-topology-audit-2026-08-05](multi-model-topology-audit-2026-08-05.md) §12 M3 · matrix Qwen row |

## 1. Objective

Implement the documented optional Qwen sidecar path:

- Warm as **H200/local sibling** on `:8009` (not Spark)
- Factory/BE choose via env (`SHINRAI_CUTOVER_ENABLE_QWEN=1`)
- When unavailable → Pipeline A / Unlimited-OCR continue (fail-soft)
- Spark unchanged

## 2. Files changed

| File | Change |
|---|---|
| `ops/laptop-qwen9b-sidecar.sh` | **New** lifecycle: status/health/enable-env/disable-env/wire/unwire/up-local/down/tunnel-hint/prove/prove-failsoft |
| `ops/laptop-qwen9b-sidecar-prove.ts` | **New** prove + `--failsoft` |
| `ops/tests/laptop-qwen9b-sidecar.test.mjs` | **New** shape gate |
| `ops/laptop-factory-cutover-up.sh` | Honor `SHINRAI_CUTOVER_ENABLE_QWEN=1`; rewrite Qwen URLs for Docker host gateway |
| `ops/h200-spark-product-cutover-env.sh` | `--scrub` preserves Qwen keys when enable flag set |
| `deploy/product/docker-compose.factory-cad.yml` | M3 opt-in comment |
| `docs/implementation/m3-qwen9b-sidecar-report-2026-08-06.md` | This report |
| `docs/implementation/era-b-cutover-status-2026-08-05.md` | M3 pointer |
| `docs/implementation/multi-model-topology-audit-2026-08-05.md` | M3 status |
| `mkdocs.yml` | Nav entry |

**Reused (unchanged contracts):** `ops/ws-qwen9b-vision.sh`, `ops/vision-tunnel.sh`, Factory `extract_sketch_qwen9b.py` fail-soft, BE `qwen9bDoc.ts` empty→null.

## 3. Files intentionally untouched

| Surface | Why |
|---|---|
| Spark runtime / ABI / residency / scheduler / admission | Frozen — Qwen is not Spark-resident |
| Hermes / SIL / Meetings / Desktop | Out of M3 |
| Fast-lane / max_llm_residents | Remains collapsed (M4 founder gate) |
| Genius mmproj / spark-vision | M5 / Spark exception |

## 4. Tests

```bash
node --test ops/tests/laptop-qwen9b-sidecar.test.mjs
# → N/N pass (no GPU required)
```

## 5. Live verification (2026-08-06 laptop)

### Fail-soft (required — sidecar absent)

```text
:8009 → down
factory :8420 → 200
bash ops/laptop-qwen9b-sidecar.sh --prove-failsoft
→ LAPTOP_QWEN9B_FAILSOFT_OK
npx tsx ops/laptop-qwen9b-sidecar-prove.ts --failsoft
→ LAPTOP_QWEN9B_FAILSOFT_OK
```

Factory `/samples` still returns `sample_count=14`. Container `FACTORY_QWEN9B_VL_URL` empty.

### Warm sidecar (operator path — needs H200 or local GPU)

```bash
# H200 (documented):
#   warm Qwen on H200 :8009
bash ops/vision-tunnel.sh <user>@<h200> 8009
bash ops/laptop-qwen9b-sidecar.sh --enable-env
bash ops/laptop-qwen9b-sidecar.sh --wire-factory
bash ops/laptop-qwen9b-sidecar.sh --prove
# → LAPTOP_QWEN9B_PROVE_OK when :8009 answers /v1/models

# Local WS GPU (Era A helper, optional):
bash ops/laptop-qwen9b-sidecar.sh --up-local   # → ops/ws-qwen9b-vision.sh
```

This laptop session: `:8009` not warm (no tunnel/GPU) — warm prove deferred to operator with H200.

## 6. Static analysis

- Lifecycle script does not reference Spark residency / ModelManager
- Factory compose Qwen URLs remain empty-default
- Enable/disable env round-trip covered by unit test
- Existing fail-soft: `qwen9b_vision_unavailable`, `qwen9bDocBase()→null`

## 7. Risks

| Risk | Mitigation |
|---|---|
| H200 VRAM contention with Spark B1 | Separate GPU or schedule; Qwen is sibling not Spark resident |
| Operator enables env without warm sidecar | Factory fail-soft; `--prove` fails closed until `:8009` up |
| Docker loopback for `:8009` | Wire path rewrites to `host.docker.internal` |

## 8. Rollback

```bash
bash ops/laptop-qwen9b-sidecar.sh --disable-env
bash ops/laptop-qwen9b-sidecar.sh --unwire-factory
bash ops/laptop-qwen9b-sidecar.sh --down-local   # if local container used
# Ctrl-C vision-tunnel SSH if open
```

## 9. Architecture preservation

| Rule | Honored |
|---|---|
| Qwen not Spark-resident | Yes |
| No Spark ABI/runtime/OAD | Yes |
| Fail-soft when absent | Yes (live prove) |
| Factory CAD stays CPU plane | Yes |
| M1 optional-off default | Yes (`ENABLE_QWEN=0`) |

## 10. Integration report

| Consumer | When ENABLE=0 | When ENABLE=1 + :8009 warm |
|---|---|---|
| Factory vision | `gemma` / genius `:8910` | `qwen9b` → `:8009` |
| Factory PixelRAG fusion | UOCR-only fail-soft | Qwen per-page fusion |
| Core BE `qwen9bDoc` | null → UOCR/deterministic | `:8009` doc lane |
| Spark | unchanged | unchanged |

## 11. Remaining work (do not start until review)

- **M4** Factory integration e2e (Designer→Factory→Spark) / founder fast-lane gate per programme
- Live warm `--prove` on H200 when GGUF served

## Operator commands

```bash
bash ops/laptop-qwen9b-sidecar.sh --status
bash ops/laptop-qwen9b-sidecar.sh --prove-failsoft
bash ops/laptop-qwen9b-sidecar.sh --tunnel-hint
bash ops/laptop-qwen9b-sidecar.sh --enable-env
bash ops/laptop-qwen9b-sidecar.sh --wire-factory
bash ops/laptop-qwen9b-sidecar.sh --prove
bash ops/laptop-qwen9b-sidecar.sh --disable-env
bash ops/laptop-qwen9b-sidecar.sh --unwire-factory
```

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
