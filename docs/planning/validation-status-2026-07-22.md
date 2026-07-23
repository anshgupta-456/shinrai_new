---
title: Validation status — is the new pipeline better? (2026-07-22)
tags:
  - factory
  - planning
  - evaluation
  - hitl
  - honesty
---

# Validation status — is the new pipeline better than the one before?

**Date:** 2026-07-22 · **Honest answer: partially — the components are validated,
the product claim is not yet.** This page exists so the distinction never blurs:
an evidence-based bet must not be quoted as a validated result.

## Validated with measurements

| Claim | Evidence | Status |
|---|---|---|
| Qwen3.5-9B is the right extraction model | [X-006](../evaluation/vlm-comparison-2026-07-22.md): macro-F1 0.92–0.99 vs Gemma 0.35–0.55 on 116 golden images; controlled, pre-registered | ✅ **measured** — the strongest evidence we hold |
| The hybrid doc lane reads more, cheaper | [X-007](experiment-log.md): empty-OCR 36.4 → 15.2 %, yield 60.6 → 69.7 %, ~35 % cheaper, fabrication at Qwen levels | ✅ **measured** — with the caveat that the operator-effort proxy did **not** move (5.44 vs 5.48, noise) |
| K-027 normalizer fixes are safe and recover mis-slotted output | Retroactive re-score of saved predictions: Qwen byte-identical, Gemma holes F1 0.17→0.95 | ✅ measured (retroactively) |
| K-010 off-plate counting was inflated | 5/16 of Qwen's flags were phantoms; 4 unit tests | ⚠ measured retroactively + unit-proven — **never re-run through a full corpus arm** |
| The HITL envelope/API works as designed | 7 lifecycle tests · 20/20 real IRs wrap · full round-trip on a production IR | ✅ functional — proves *works as designed*, **not** *better* |

## NOT validated

1. **The central pivot claim — HITL produces better outcomes than autonomous —
   has zero measurements behind it.** No operator has used the flow; zero jobs
   validated; measured edit-time and auto-accept (the M3 layer) do not exist. All
   time-saved figures in current reports are the **modeled** cost constants from
   the [HITL benchmark spec](../evaluation/hitl-benchmark.md) §3, labeled as such.
2. **The M0 exit criterion has not run**: 68-corpus A/B with `FACTORY_HITL=1`
   proving envelopes everywhere AND a byte-identical AI-only lane with the flag
   off. Only a 20/20 wrap smoke exists.
3. **"Better" changed definitions mid-flight.** On the old metric nothing improved
   — every arm is still 0/68 quote-ready. The pivot's argument is that quote-ready
   was the wrong metric (best-arm drawings still need 1.3–5.4 corrections —
   assistance territory, not autonomy). That is an *argument from measurements*,
   not a *measurement of the new product*.

## The validation plan, in cost order

| Step | Cost | What it proves |
|---|---|---|
| **V1 · M0 A/B run** — 68 corpus, flag on vs off | one corpus pass, no extra GPU | envelopes generate everywhere; AI-only lane unperturbed (byte-identical reports) |
| **V2 · First measured validation sessions** — a human validates ~10 drawings via the new API | hours of annotator time (converges with the R-2 stub pass) | first **measured** edits/drawing + edit time from the audit stream; replaces modeled constants |
| **V3 · The falsifiable comparison** | derived from V2 | measured review time vs manual digitization time; measured auto-accept vs the golden layer's 86 % |

**Falsification criteria (pre-registered):** if V2's measured review time per
drawing is not clearly below manual digitization time, or measured auto-accept
lands far below the golden layer's ~86 %, **the HITL bet is wrong** — and that
must be known before the M2 frontend investment, not after.

## Rule going forward

Every claim about the v2 pipeline carries one of two labels: **measured** (cite
the run) or **modeled/designed** (cite the assumption). The
[experiment log](experiment-log.md) remains the arbiter; this page is superseded
entry-by-entry as V1–V3 produce numbers.
