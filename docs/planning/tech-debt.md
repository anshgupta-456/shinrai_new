---
title: FACTORY technical debt register
tags:
  - factory
  - planning
  - living-doc
---

# FACTORY technical debt register

**Living document.** Debt is recorded with its **interest rate** — what it costs per
month if left — because that, not size, is what should drive repayment order. Debt
taken deliberately is fine; debt taken silently is not. Add a row whenever a shortcut
ships.

Last updated: 2026-07-20.

| ID | Area | Debt | Why it was taken | Interest (cost of leaving it) | Repay | Effort |
|----|------|------|------------------|-------------------------------|-------|-------:|
| **D-001** | Eval | `geometry_honesty` **copied** into v2 rather than imported | v1 module drags `httpx` + factory imports into the metrics package | **High.** Two copies of the release-blocking honesty scorer will drift, silently, on the one metric where being wrong is worst | F-002 | 0.5d |
| **D-002** | Eval | Harness computes doc context from the pre-pipeline payload and clobbers the pipeline's | Written before the doc-lane markdown path existed | **Critical — already realised.** Produced one wrong conclusion (L-008) | F-001 | 0.5d |
| **D-003** | Vision | `circles.py` exists, is validated at 92 % recall, and is **not imported** anywhere in the parse path | Injection deferred pending 57 % exact-count | **Critical.** Paid-for engineering delivering zero value while `no_entities` sits at 51 % | F-010 | 1w |
| **D-004** | Vision | `detect_lines` is 24-row run-length sampling used only to count views, but sits in a module named as if it detects geometry | Sufficient for family classification | **Medium.** Actively misleads readers into thinking a line-detection lane exists | F-011 | — |
| **D-005** | Kernel | `no_entities` appended **on top of** the real reason by stub emitters | Simplest way to satisfy the IR contract | **Medium.** Root cause hidden behind a symptom code; inflates one number and hides five | K-015 | 2d |
| **D-006** | Eval | `experiments/` gitignored; no run retained | Artifacts are large | **High.** No history at all; cannot answer "did this help?" | F-004 | 2d |
| **D-007** | Eval | `require_total: 69` against a 68-drawing corpus | Guide PDF counted as a sample | **High.** Release gate cannot pass its own coverage check | F-003 | 0.5d |
| **D-008** | Eval | Gate thresholds applied at n=14 with no CI | Corpus was what existed | **High.** Gate cannot separate regression from noise; will block good work or pass bad | F-025 | 1w |
| **D-009** | Kernel | `document_context` tested only against inline synthetic clean text (6 tests) | Written before real corpus access | **Medium.** No regression protection on the actual input shape | F-022 | 1d |
| **D-010** | Kernel | `hole_normalize` returns *all* holes off-plate when no primary rect exists | Fail-safe default | **Medium.** Inflates `holes_off_plate`, misdirecting effort | F-023 | — |
| **D-011** | Eval | `score_engineering` (material/tolerance/intent) exists in v1, never wired into v2 | v2 scope | **Low-medium.** A whole scoring dimension unused | — | 2d |
| **D-012** | Ops | `bench-v2` wrapper usage omits `images`, `scale`, `compare` | Modes added later | **Low.** Capability is undiscoverable | — | 0.5h |
| **D-013** | Emit | AP242 silently falls back to AP214 | Fail-soft chosen over failing the job | **Medium.** Ships a different standard than claimed; 0/14 currently | F-034 | 3d |
| **D-014** | Eval | `run.concurrency` documented as unused | Not implemented | **Low.** Full runs are serial; a config knob that does nothing is a trap | — | 2d |
| **D-015** | Docs | Two eval generations coexist (v1 `eval/`, v2 `benchmark/`), v1 marked deprecated but still the ops call-site | Strangler migration incomplete | **Medium.** Two places to change, two places to drift; `ops/` still calls v1 | — | 1w |

## Repayment guidance

**Repay first — highest interest, lowest effort:** D-002, D-007, D-001, D-012. Roughly
two engineer-days, and D-002 has *already* cost a wrong conclusion.

**Repay because it blocks everything else:** D-006 and D-008. Without history and
statistics you cannot demonstrate that any other repayment worked.

**Repay because it is unrealised value, not just risk:** D-003. This is the only row
where the debt is *idle completed work* rather than a shortcut — the fastest path from
"paid for" to "delivering".

**Accept for now, with eyes open:** D-011, D-014, D-015. Real but not on the critical
path; D-015 in particular should be repaid deliberately after P1, not opportunistically
during it.

## Rule for new debt

Any shortcut that ships gets a row here **in the same PR**, with its interest rate
stated. Debt taken deliberately and recorded is a normal engineering trade-off; debt
taken silently is how a benchmark ends up unable to compare two runs.
