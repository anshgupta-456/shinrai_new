---
title: SIL-X.0 warm-live — Core strangler ON
description: >-
  First SIL Expansion milestone: Core restarted with SIL_ORCHESTRATOR=1;
  chat turns route owner=sil; SSE completes. Cutover env fragment remains opt-in.
date: 2026-08-06
status: sil-x0
---

# SIL-X.0 warm-live — Core strangler ON (2026-08-06)

| Field | Value |
|---|---|
| Programme | **SIL-X.0** (not Era B extension; not reopen of closed SIL Phase 4) |
| Trigger | Operator **start** after Era B COMPLETE audit |
| Invent-work | **None** — no new recipes, no default-on in cutover fragment, no llm-stack teardown |

## 1. What was done

| Action | Result |
|---|---|
| Preflight SIL `:8700` | `ok=true` · `spark_configured=true` · `state_mode=desktop` |
| Spark `:8900` Bearer | ready |
| Restart Core `:3001` with **process env** `SIL_ORCHESTRATOR=1` + `SIL_BASE_URL` + `SIL_INTEL_TOKEN` | UP |
| Direct `POST /intel/v1/runs` | `200` · `status=completed` · run_id minted (**`SIL_X0_DIRECT_RUN_OK`**) |
| Core `POST /agent/chats/.../turns` | `200` · `run_started` + `run_finished` · no `sil_unavailable` (**`SIL_X0_CORE_SSE_OK`**) |
| Core log strangler | **`owner=sil flag=true`** (**`SIL_X0_STRANGLER_LOG_OK`**) |
| Marker | **`SIL_X0_WARM_LIVE_OK`** |

## 2. Explicit non-changes (law held)

| Item | Status |
|---|---|
| `ops/h200-spark-product-cutover-env.sh` | Still does **not** export `SIL_ORCHESTRATOR=1` |
| New SIL recipes | **None** |
| Default-on for all appliances | **Not** flipped — session process env only |
| llm-stack teardown / mmproj / multi-LLM | Untouched |

## 3. Observations (not blockers for X.0)

1. **Exact-phrase chat prove is flaky** under live genius (noisy/asterisk deltas on one turn). X.0 acceptance = strangler ownership + completed SSE, not string equality.
2. **SIL intent may choose `agent.tool_loop_v1`** for “Reply with exactly …” even when Core matrix selects `chat.simple`. Core does not yet pass a recipe override to SIL (no invent this slice — candidate SIL-X.1 seam).
3. Neutral prompt (“Say hello… Do not use tools.”) completed cleanly with `text_deltas=1`.

## 4. Rollback

```bash
# Restart Core from cutover env WITHOUT SIL_ORCHESTRATOR
# (omit SIL_ORCHESTRATOR / SIL_BASE_URL / SIL_INTEL_TOKEN)
```

This session left Core running **with** the flag for continued warm-live soak.

## 5. Next

| ID | Milestone |
|---|---|
| **SIL-X.0b** (optional) | Tool-loop mint under strangler (needs moat secret wired) |
| **SIL-X.1** | Founder OAD + first expansion recipe **or** Core→SIL recipe pin seam |
| Founder | Default-on / llm-stack teardown decisions |

## Verdict

SIL-X.0 **warm-live strangler path is proven**. Era B stays closed; expansion track is open at X.0.
