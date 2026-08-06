---
title: Post-M6 repository consistency audit — STOP report
description: >-
  Phases 1–9 audit after Era B + programme M1–M6. Verdict: repository matches
  architecture on the cutover path; remaining work is founder-gated. No invent-work.
date: 2026-08-06
status: audit-complete
authority: >-
  era-b-cutover-status-2026-08-05 · multi-model-topology-audit ·
  inference-topology-server-local · product-ws-to-spark-local-matrix ·
  cursor-wiring-brief · platform-integration-progress · spark-parallel-tracks ·
  projects/spark/config/inference-topology.json
---

# Post-M6 repository consistency audit — STOP report

| Field | Value |
|---|---|
| Date | 2026-08-06 |
| Mode | **Audit first** — implement only if genuine drift/bugs |
| Verdict | **Repository matches architecture on the Era B cutover path.** |
| Invent-work | **NO** |
| Code changes this session | **Docs only** — stale Factory-DOWN graph line in multi-model audit |
| Action | **STOP** — remaining items require founder / operator decisions |

> **Binding quote from task:** *If everything is already implemented and only founder-blocked items remain, STOP. Do NOT invent work.*

---

## Executive verdict

```text
Repository matches architecture. Remaining work requires founder decisions.
```

| Plane | Status |
|---|---|
| Spark Phase 3 (residency/scheduler/admission/ABI) | Complete — **untouched** |
| Platform Integration / SparkClient | Complete |
| Era B cutover (genius `:8910`, Spark `:8900`, OCR/ASR) | Complete |
| Programme M1–M6 | Complete (hygiene, Factory CAD+integration, Qwen fail-soft, Meetings, SIL wiring) |
| Founder-deferred (SIL default on, llm-stack teardown, mmproj, multi-LLM OAD) | **Open by design** |

---

## 1. Architecture audit (Phase 1 — consistency)

### Binding law held

| Law | Evidence |
|---|---|
| `max_llm_residents=1` | `inference-topology.json` + Spark B1 bringup |
| Fast-lane collapsed under cutover | Cutover env blanks `SHINRAI_FASTLANE_*`; hygiene tests |
| Product OCR ≠ Spark `/v1/ocr` | `SIL_PRODUCT_OCR_URL` / localFirst extract refuse |
| Factory / Meetings / SIL not in Spark | CAD `:8420` CPU; ASR `:8211`; SIL `:8700` → Spark HTTP only |
| No new OAD / no Spark redesign | No residency/ABI edits in this programme |

### Stale surfaces (classified)

| Class | Finding | Action |
|---|---|---|
| **CRITICAL if wrong path used** | Base `deploy/product/docker-compose.yml` still defaults `:8003`/`:8004`/`llm-qwen9b` | **Intentional rollback path** — Era B requires `-f docker-compose.spark-cutover.yml`. Do **not** delete without founder teardown go. |
| **CRITICAL if wrong path used** | `ops/ws-product-deploy.sh` defaults Era A genius+FastLane; no spark-cutover | Same — WS classic deploy ≠ laptop cutover. Documented matrix: cutover uses `ws-product-spark-cutover.sh` / H200 scripts. |
| **MEDIUM** | `.env.example` still has uncommented `:8003` preferred-over commented `:8910` | Dual-path footgun; **not** invent-work to flip until llm-stack teardown approved |
| **MEDIUM** | `deploy/llm-stack/` still exists (CPU stub + README) | Explicitly deferred teardown in era-b §8 |
| **INFO** | AGENTS.md / historical STATUS blocks mention Era A ports | Historical brain — not live cutover |
| **INFO** | Conductor comments say “E4B Worker” | Runtime collapses to genius; classifier-only |

### Cutover path consistency — GREEN

| Check | Result |
|---|---|
| `h200-spark-product-cutover-env.sh` genius `:8910` | OK |
| FastLane / Qwen blank | OK (M1) |
| `SIL_SPARK_*` → `:8900`; `SIL_ORCHESTRATOR` not default 1 | OK (M6) |
| Factory CAD compose laptop CPU | OK (M2/M4) |
| Meetings ASR `:8211` | OK (M5) |
| Hygiene + M2–M6 prove scripts present | OK |

---

## 2. Implementation drift report (Phase 2)

| Subsystem | Documented | Code | Drift |
|---|---|---|---|
| SparkClient | Complete | `BE/src/lib/sparkClient.ts` | None |
| Core ↔ Spark | Complete | cutover compose + env | None on cutover path |
| Hermes ↔ genius | Complete | `:8910` + Bearer | None |
| llm.ts | Complete | FastLane→genius fallback | Soft: bare `:8003` if no env |
| GBrain ↔ Spark | Complete | embed/rerank backend=spark | None |
| Factory CAD/integration | M2/M4 done | compose + proves | None |
| Meetings | M5 done | TranscriptIR + ASR | None (full ADR kernel deferred by design) |
| SIL | M6 done | client + strangler + env | Opt-in off by design |
| OCR | P5-C4 | Unlimited path | None |
| ASR | Complete | `:8211` | None |
| Conductor | Classifier | `planTurn` logs complexity | None (no model switch) |
| RunStore / Desktop | Phase 5–6 | SIL desktop mode | Parallel track; not Era B invent |

**Hard gaps against COMPLETE ledger: none.**

---

## 3. Founder deferred items (Phase 3)

### A — Default SIL enablement (`SIL_ORCHESTRATOR`)

| Question | Answer |
|---|---|
| Current default | **Off** (`!== "1"` → Hermes) |
| Accidental? | **No** — intentional (M6: unstarted `:8700` must not break chat) |
| Fix? | **Leave unchanged** |

### B — Product WS `llm-stack` retirement

| Question | Answer |
|---|---|
| Directory exists? | **Yes** — `deploy/llm-stack/` |
| Required by cutover? | **No** |
| Delete now? | **No** — era-b: teardown after sustained green + operator go |
| Migration prep | Operator uses spark-cutover compose; classic `ws-product-deploy` remains Era A rollback until founder signs teardown |

### C — Warm-live SIL proof

| Question | Answer |
|---|---|
| Soft prove | **Done** — `LAPTOP_SIL_M6_PROVE_OK` (matrix, recipes, fragment; live health DEGRADED when tunnels down) |
| Live chat under `SIL_ORCHESTRATOR=1` | **Not required for M6 close**; needs warm `:8700`+`:8900` |
| This session | Tunnels/SIL not assumed up — **no invent live prove without environment** |

### D — Operations drift

| Surface | Cutover docs | Ops scripts | Agree? |
|---|---|---|---|
| Ports 8900/8910/9010/8211/8420/8700 | Yes | Yes | Yes |
| Tunnel list | Yes | `h200-spark-laptop-tunnel.sh` | Yes |
| Factory laptop | Yes | `laptop-factory-*` | Yes |
| SIL opt-in | Yes | cutover comments | Yes |

---

## 4. Optional sidecar verification (Phase 4 — verify only)

| Component | Fail-soft | In Spark? |
|---|---|---|
| Qwen9B | Empty URL → skip / Pipeline A (M3) | **No** |
| PixelRAG | Deferred until Pipeline A fails | **No** |
| Factory Designer/QA | `:8910` genius | **No** (OpenAI proxy) |
| Factory Render/Compile | `:8421/:8422` CPU | **No** |

No implementation. Posture matches docs.

---

## 5. Multi-model audit (Phase 5 — verify only, DO NOT IMPLEMENT)

| Assumption | Held? |
|---|---|
| Sole Spark LLM = genius | **Yes** (`max_llm_residents=1`) |
| No code requires Spark-resident Qwopus | **Yes** on cutover path |
| Optional = Qwen sidecar only | **Yes** |
| Conductor does not switch models on complexity | **Yes** |

**No implementation.**

---

## 6. mmproj readiness (Phase 6 — DO NOT IMPLEMENT)

If founder later approves Spark vision, expect changes **only** in Spark (forbidden today without exception):

| File / area | Change needed |
|---|---|
| `projects/spark/models/gemma-4-26b-a4b-qat/model.yaml` | Projector path field |
| `projects/spark/src/spark/plugins/args.py` | Emit `--mmproj` (gap documented in-file) |
| `inference-topology.json` notes | Clear “resolver gap” |
| Stage9 / live prove | Multimodal `/v1/generate` caption |

**Product plane:** Hermes/BE already talk OpenAI proxy — no product redesign for vision once Spark emits it.

**No implementation this session.**

---

## 7. Legacy cleanup (Phase 7)

| Candidate | Verdict |
|---|---|
| Delete `deploy/llm-stack` | **Blocked** — founder/operator teardown gate |
| Blank base compose FastLane defaults | **Blocked** — breaks Era A rollback / classic WS deploy until cutover is sole path |
| Strip AGENTS.md Era A history | **No** — project brain historical |

**No deletions.**

---

## 8. Bug report (Phase 8)

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| DOC-1 | Low | Multi-model audit §1 still said Factory API DOWN | **Fixed** this session (graph updated) |
| OPS-1 | Medium (path) | Base compose / `ws-product-deploy` Era A defaults | **Not a cutover bug** — dual-path by design until teardown |
| DOC-2 | Low | Conductor “E4B” comments | Cosmetic; no runtime bug |

**No runtime code bugs requiring redesign.**

---

## 9. Files modified

| File | Change |
|---|---|
| `docs/implementation/multi-model-topology-audit-2026-08-05.md` | §1 graph: Factory M2/M4 + SIL optional (was stale DOWN) |
| `docs/implementation/post-m6-repository-consistency-audit-2026-08-06.md` | **This report** |
| `docs/implementation/era-b-cutover-status-2026-08-05.md` | Pointer to this STOP audit |
| `mkdocs.yml` | Nav entry |

## 10. Files intentionally untouched

Spark runtime · ModelManager · admission · scheduler · dispatch · ABI · Hermes · Core strangler matrix values · Factory CAD kernels · Meetings ADRs kernel · GBrain · Ingest · `deploy/llm-stack` · base `docker-compose.yml` Era A defaults · `SIL_ORCHESTRATOR` default.

---

## 11. Tests executed

| Gate | Result | Note |
|---|---|---|
| Full pytest / ruff / mypy / import-linter / Spark GPU | **Not re-run this session** | Audit-only STOP; no code under test changed |
| Prior programme proves (M1–M6) | Documented green in era-b §4 | Authority for COMPLETE claim |
| Recommendation | Operator may re-run `npx tsx ops/laptop-*-prove.ts` when tunnels warm | Optional sustainment |

---

## 12. Verification report

| Check | Result |
|---|---|
| Architecture docs agree with cutover scripts | **Pass** |
| Programme M1–M6 artifacts present | **Pass** |
| No Spark multi-LLM assumption on cutover path | **Pass** |
| Founder-blocked items remain blocked | **Pass** |

---

## 13. Risk assessment

| Risk | Level | Mitigation |
|---|---|---|
| Operator runs base compose without cutover | Medium | Use matrix ONE-command path; hygiene validates cutover fragment |
| Premature llm-stack delete | High if done now | Leave until founder go |
| Flip `SIL_ORCHESTRATOR=1` without `:8700` | High | Keep opt-in |
| Invent mmproj without Spark exception | Forbidden | STOP |

---

## 14. Rollback instructions

Cutover is additive:

```bash
# Stop cutover Core override (if up)
bash ops/ws-product-spark-cutover.sh --down   # returns to base compose defaults

# Park H200
bash ops/h200-server-teardown.sh --all
```

No Spark ABI rollback needed (untouched). Doc-only fix: revert multi-model audit §1 graph if desired.

---

## 15. Deployment / runtime impact

| Impact | This session |
|---|---|
| Deployment | **None** — no image/compose runtime change |
| Runtime | **None** |
| Architecture preservation | Spark / Factory / Meetings / SIL / Core / Hermes **unchanged** |

---

## 16. Architecture preservation proof

| Absolute rule | Honored |
|---|---|
| No Spark redesign / residency / admission / ABI | Yes |
| No Platform / Factory / Meetings / SIL / Core / Hermes / GBrain / Ingest redesign | Yes |
| No new OAD / no multi resident Spark LLM | Yes |
| Factory/Meetings/SIL not moved into Spark | Yes |
| Spark remains AI runtime only | Yes |

---

## 17. Future founder-blocked items

1. **New OAD** — Spark co-resident Qwopus / `max_llm_residents>1`  
2. **Spark exception** — mmproj / spark-vision (`args.py` + manifest field)  
3. **Operator go** — default `SIL_ORCHESTRATOR=1` after warm-live proof  
4. **Operator go** — retire/delete Product WS `llm-stack` + flip base compose defaults to cutover-only  
5. **Optional** — audit-track Conductor complexity UX polish (logging only; no model switch)  
6. **Deferred product** — full Meetings ADR orchestrator kernel (beyond M5 additive)

---

## 18. Remaining work after this audit

**No implementation backlog under current law.**

Sustainment only:

1. Re-prove ports when bringing laptop+H200 up (`h200-laptop-cutover-prove`, Factory, SIL soft/live).  
2. Await founder decisions on §17.  
3. Do not invent Phase 4–7 code.

---

## STOP line

```text
Repository matches architecture. Remaining work requires founder decisions.
```

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
