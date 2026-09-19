# DRAWING PIPELINE — 10b goldens · 10c reachability

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-19** · Branch: `feat/linear8-pipeline`
Spec of record: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §7A.5 · §7A.7 · §4A · build-order **10b** · **10c**
Ledger: [`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md)

This is the **working document** for the two spec rows that are still ❌ after Stages 1–9 unit-closed. They are not a tenth pipeline stage. The funnel is still RENDER → READ → MEASURE → ASSEMBLE → INTERPRET → REPRESENT → BUILD → VERIFY → DELIVER.

**10b** freezes one representative job per §4A document class so a later diff is reviewable. **10c** makes the nine-instance bug class a failing test: a name on a `FUNCTIONS` table that nothing in production calls.

**11** Dual 69 A/B vs `pipeline_a` stays **measurement**, not a code gate. Dual 69 stays stopped. `:8009` is not killed. SAM/M-LSD/ESRGAN files are not downloaded. OCCT / CadQuery / build123d are not installed. Sidecar `FACTORY_PIPELINE_MODE` is not wired (`factory_pipeline.py` is not in this checkout).

---

## Why this slice exists

Stages 1–9 can be green while a registered operator is never invoked. That is the nine-instance class: the table looks complete, the funnel never reaches the row, and the defect is silent until a drawing needs it. Spec §7A.5 / 10c: `test_every_registered_operator_is_reached` plus **every classical producer wins once**.

A golden set is possible only because output is deterministic and the plane is fingerprinted (§7A.1 / §7A.7). **A diff is not a failure; an unexplained diff is.** The five frozen jobs are synthetic (injected pages, no live OCR, no Qwen POST), one per §4A class: CAD ink · hand-drawn · bundle · multi-part · annotated.

---

## What this slice receives

| Input | Source | Why it is here |
|---|---|---|
| `FUNCTIONS` tables | geometry · ocr · evidence · semantic · ir · cad · pipeline | 10c walks these, not a second registry |
| `engine.CLASSICAL` | `geometry/engine.py` | producer names that must win once |
| synthetic jobs | tests | 10b classes; no corpus PDF, no `:9011` |

This slice does **not** receive: a live Dual 69 run, a Qwen POST, OCCT, SAM weights.

---

## What this slice does / does not

**Does:** freeze a contract snapshot of five synthetic `pipeline.run` jobs · fail if a `FUNCTIONS` name is never invoked from production · fail if a classical producer never appears in `sources` of a kept fit · keep `status: "proposed"` on those jobs.

**Does not:** OCR a customer PDF · POST to `:8009` · crop a part · install OCCT · download learned weights · treat Dual 69 as a unit gate · write `verified`.

---

## Data contract

**10b** snapshot (JSON under `tests/goldens/`):

```
{ class, parts, cam_primitives, verify_status, verify_checks, driving_false }
```

Volatile pools (`measure` residuals, minted timestamps, plane probe times) are **not** in the snapshot. `pipeline_version` from `runtime.fingerprint` is recorded beside the file, not as a skip-score.

**10c** empty set means every registered name is reached. Unknown extra `FUNCTIONS` keys fail the test, not skip it.

---

## Named functions

```
pipeline.run              ← five golden jobs
runtime.fingerprint       ← plane identity beside a golden
cad.dof                   ← must be reached from cad.build (not only tests)
ocr.pdftext               ← must wrap extract_runs on the funnel
engine.measure            ← every CLASSICAL producer wins once
```

`pipeline.crop` is still `KeyError`. `cad.crop` is still `KeyError`.

---

## Tests this slice owns

| # | Input | Must produce |
|---|---|---|
| **10c** reach | every `FUNCTIONS` table | each name is invoked from production (not only the table `__init__`) |
| **10c** win | `engine.CLASSICAL` | each producer appears in `sources` of a kept fit at least once |
| **10b** CAD ink | circle + `φ12` | frozen snapshot matches `cad_ink.json` |
| **10b** hand-drawn | stroke rectangle + boxed `×4` | `hand_drawn.json` |
| **10b** bundle | two pages, footer `1/2` `2/2` | `bundle.json` |
| **10b** multi-part | `①` / `②` | `multi_part.json` |
| **10b** annotated | red / highlighter RGB | `annotated.json` |

Mutant: drop `cad.dof` from `cad.build` → 10c goes red. Mutant: store a golden that includes a live URL → the snapshot test stays free of network keys.

---

## What this slice does not do

| Later / elsewhere | Why it is not this slice |
|---|---|
| **11** Dual 69 A/B vs `pipeline_a` | measurement leftover; user-stopped; not a unit gate |
| Sidecar `FACTORY_PIPELINE_MODE` | `factory_pipeline.py` not in this checkout |
| OCCT BRepCheck / STEP | Stage 8 leftover, fail-soft |
| Learned weights | undeployed → `()` |
| Killing `:8009` | not required |

---

## Gates

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_every_registered_operator_is_reached.py tests/test_goldens.py -q
uv run pytest tests/ -q
```

Must stay green: 10c reach · 10c producer wins · five goldens match · `pipeline.py` <200 lines · no `crop` · 0c still free of `openai_compat` · missing OCCT does not fail the suite.

Python 3.12 · **535 passed**, 1 skipped / 36.47 s / exit 0 (2026-09-19). `pipeline.py` 189 lines. Dual 69 / **11** stays measurement.
