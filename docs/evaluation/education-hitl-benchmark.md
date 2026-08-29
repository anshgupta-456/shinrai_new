---
title: Education HITL benchmark specification
tags:
  - education
  - evaluation
  - benchmark
  - hitl
---

# Education HITL benchmark specification

**Status:** canonical from 2026-08-29 · the Education counterpart of
`hitl-benchmark.md` (Factory, 2026-07-22) · owner: education eval.

Factory scores **operator work removed**; Education scores **teacher work
removed**: a sheet that arrives pre-graded and needs one correction at the seal
is a success, not a failure. The unit of merit is **teacher-minutes per sheet**.

## 1. What is measured

Served live by `GET /agent/gradebook/hitl` (ns-scoped, no-store, reporting
only — it gates nothing). Computed by `BE/src/lib/educationHitlReport.ts`.

### Layer M — measured (product telemetry)

| Metric | Definition |
|---|---|
| **Review seconds** | `resolved_at − created_at` per `grading_commit` draft (both stamped by the store; a missing pair is excluded, never counted as 0). Median + p90; mean over reviews ≤ 30 min (a draft sealed the next morning is a parked overnight pre-grade, not attention time — excluded from the mean, kept in p90, counted as `capped_outliers`) |
| **Zero-edit rate** | sealed grades whose submission carries no rubric adjustment (§5.1 records) / sealed grades — the "accepted as drafted" fraction |
| **Item auto-accept rate** | 1 − corrected items / graded items |
| **Teacher minutes per sheet** | median review seconds / 60 — **the headline** |

### Layer C — modeled (edit-cost doctrine, Factory §3 applied to grading)

Constants embedded in every report — *estimates pending telemetry*; they shift
absolute minutes but cannot reorder cohorts (ranking uses measured counts):

| Action | s |
|---|--:|
| hand-grade base (blank sheet) | 60 |
| hand-grade one item | 45 |
| review base (pre-graded sheet) | 25 |
| fix one item at the seal | 15 |

`T_manual = base + items × 45` · `T_hitl = 25 + corrections × 15` ·
**time_saved_ratio = 1 − T_hitl / T_manual**, pooled over sealed grades.

### Layer T — trust (unchanged, non-negotiable)

False confidence stays the release gate (E-003/E-004: FC = 0), and the teacher
seals everything. A faster seal bought by hiding flags is a regression, not a
win — the evidence/consistency advisories are inputs to review time, never
tunable against it.

## 2. Protocol for a measured cohort (the live half)

1. One class set (≥ 20 sheets), one deployed SKU, one git SHA recorded.
2. Overnight pre-grade mints drafts; the teacher reviews at the normal morning
   session — no coaching, no stopwatch theater; the store stamps everything.
3. Pull `GET /agent/gradebook/hitl` after the session; the report is the
   result artifact. Record it in the eval report with the SHA.
4. Paired comparison across configs (e.g. before/after a Tier-1 change) uses
   the same class + same teacher; single-run deltas under ~10 % are noise
   (the X-004/X-005 lesson).

## 3. Honest limits

* `T_manual` is modeled, not measured — measuring hand-grading would require
  teachers to grade without the product. The report never mixes the layers.
* Review seconds include reading time a teacher would also spend manually;
  the metric is comparable across configs, not an absolute labor claim.
* The corrections window is the recent-N adjustments view (window size is
  embedded in the report); a cohort larger than the window under-counts edits.
