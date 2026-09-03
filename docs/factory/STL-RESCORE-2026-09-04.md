# STL ground-truth re-score on HEAD `ecb731d3` — 2026-09-04

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Re-run of the 2026-09-03 run-4 measurement, on the committed and pushed HEAD, with the
same corpus (`D:\stl`, 5 drawing+STL pairs) and the same sampling config — `ATTEMPTS=3`,
`freq_penalty=0.15`, `dim_budget=12`, seeds `1000+attempt`, all repo defaults, so the
knobs did not have to be re-set to reproduce run 4.

Services: genius `:8003` and Qwen3.5-9B VLM `:8009` on the GPU box (192.168.2.69),
PaddleOCR-jpn `:8829`, local ingest `:8209`, gbrain `:8210`, factory API `:8420`
restarted on HEAD. Unlimited-OCR `:9010` was down, as in run 4.

Raw evidence: `scratchpad/rescore/pairs/<name>/` — inputs, job record, every recorded IR
stage, OCR text, repair status, log excerpt, score.

## Result: still 0/5. The score did not move; the DIAGNOSIS did.

| Pair | Extracted | STL truth | JSON repair? | Vision issue? | Final |
|---|---|---|---|---|---|
| complex_drawing_1 | w 495 · h 660 · t 6 — **all three exact** | 495 × 660 × 6 | **yes** (`fix_brackets`) | **no** | NO-CAD `dimension_mismatch` |
| complex_drawing_2 | nothing — no entities | 600 × 480 × 15 | no | **yes** | NO-CAD `multi_part_drawing`, `no_entities` |
| easy_drawing_1 | 72 × 54, **t 8 exact**, 153 features | 186 × 80 × 8 | **yes** (`largest_json_span`, `fix_brackets`) | **partly** — outline wrong, feature count runaway | NO-CAD `holes_off_plate` |
| normaldrawing_1 | **w 1150 exact**, h 765, t 32 | 1150 × 600 × 191 | no | **partly** — width exact, height/thickness wrong | NO-CAD `dimension_mismatch` |
| normaldrawing_2 | 20 × 20, t 2 | 220 × 761.6 × 19.2 | no | **yes** — 97 % off | FAIL wrong size |

The bracket bug reproduced exactly as recorded, on the same drawing, and the repair fired
(`[factory] vision JSON repaired via fix_brackets`). It is no longer costing us readings.
It was never the only thing standing between this corpus and a solid.

## The headline finding: on `complex_drawing_1` the pipeline HAD the right answer and discarded it

Its own final IR carries both of these, targeting the same field:

    w      495.0 -> plate.w        <- correct, matches the customer's STL exactly
    h      660.0 -> plate.h        <- correct
    t        6.0 -> plate.t        <- correct
    ocr_w  991.0 -> plate.w        <- OCR misread
    ocr_h  911.0 -> plate.h        <- OCR misread

and resolves the plate to **991 × 911**. Then `dimension_mismatch` fires — because ten
dimensions disagree with the geometry the resolver just chose over them. The part was read
correctly, and the pipeline reported that correct reading as a defect.

**This refutes the "outline doubling / chain-sum" hypothesis** recorded on 2026-09-03.
That reading rested on 991/495 = 2.002×, but 911/660 = 1.38×, so no single doubling
explains both. The real source is `metadata.source: constraint_graph` — Pipeline A built
a 991 × 911 plate from the OCR text (`991` and `0911` appear verbatim in the OCR dump of
this rotated JA scan), and the VLM's correct reading lost to it downstream.

## Root cause, confirmed by executing the code rather than reading it

`kernel/factory_kernel/resolve.py::_apply_dimensions::_pick_edge`. Its docstring says it
exists so that a *later OCR underfit* cannot overwrite a better labeled size — a real bug,
correctly fixed. But the rule it implements is **"prefer the larger"**, and that is not
the same property. A labeled dimension SMALLER than the entity's current value can
essentially never win: it must clear `best >= current * 1.5` or `best >= current * 0.9`.

Exercised directly on the candidate sets this run produced:

| candidates | entity | picked | truth | |
|---|---|---|---|---|
| labeled 495 vs `ocr_w` 991 | 991 | **991** | 495 | WRONG |
| labeled 660 vs `ocr_h` 911 | 911 | **911** | 660 | WRONG |
| labeled 1150 vs `ocr_w` 57 | 57 | **1150** | 1150 | ok |
| labeled 765 vs `ocr_h` 50 | 50 | **765** | 600 | wrong (for another reason) |

The guard works when OCR under-reads and fails when OCR over-reads, which is exactly the
asymmetry a "bigger is righter" heuristic produces. `normaldrawing_1` is the same rule
getting the right answer, which is why this was not visible before a corpus with both.

## Corrected failure classification

Not "the VLM cannot read drawings":

* **1/5 pure pipeline defect** — `complex_drawing_1`: extraction exact, resolver overrode it.
* **1/5 partial** — `normaldrawing_1`: width exact, height and thickness wrong.
* **3/5 genuine extraction problems** — `complex_drawing_2` (no entities at all),
  `easy_drawing_1` (outline wrong, 153 features), `normaldrawing_2` (97 % off).

Thickness is read correctly wherever it is read at all (6, 8 exact), which is consistent
with run 4's finding and is not a coincidence worth ignoring: the thickness lane is the
one with a dedicated harvest path.

## Evidence gap to close before the next run

**The raw pre-repair model bytes are not persisted.** `json_repair.txt` records that a
repair ran and which rules fired, and `ir_stage0` is the earliest parsed IR, but the exact
broken text is gone. For a lane whose headline bug was one character, that is the wrong
thing not to keep. One-line fix, before the next measurement.

## What this says about the next step

`_pick_edge` is a contained fix with a real regression risk in both directions, and it
needs the golden corpus to land safely — it is the rule that protects `normaldrawing_1`.
It should not be changed by intuition.

It is also precisely what §6 re-projection would have caught: a 991 × 911 plate does not
project onto a 495 × 660 drawing at any IoU. `verify_report.reprojection` was **null** on
every one of these five jobs — the check exists, is tested, and is not wired into this
path. That is §10's work, and this run is the argument for doing it.

---

## Addendum — 2026-09-04: what shipped after the re-score

In the founder's order, each verified against the corpus evidence above and gated on
the three suites (kernel 524 · vision 257 · api/eval 45, each with only its one
pre-existing failure).

1. **Resolver** (`84d10a8e` tests → `3a01593c` fix → operator stamp + `ocr_d1` fix in
   the §10 commit). Geometric dimensions carry `source`; `_pick_edge` ranks by it.
   The regression pair (495 must beat 991; 1150 must keep beating 57) is 5/5. Operator
   provenance is stamped on all three HITL write paths, by diff, never by blanket. The
   design review found and I closed a regression in the unstamped fallback (Ø100 → Ø9).
2. **Raw VLM persistence** (`43fd1738`). Every attempt: raw, repaired, rules, parsed,
   seed/attempt as sent, model/lane/pass. `<job_dir>/trace/extractions/`, no route.
3. **§10 re-projection spine.** `verify_report.reprojection` is non-null wherever the
   page can be read. Front view only, by design. One funnel for all eight verify sites.
   Gate is **advisory by default** (`FACTORY_REPROJECTION_GATE=hard` to block) because
   `MIN_VIEW_IOU` is uncalibrated. The resolver-side scorer exists, is fed, and is
   **off by default** (`FACTORY_EDGE_SCORER=1`).

**Found by the new check on its first run:** `merge.py` assigns the larger of "the two
largest linears" to WIDTH — parts are assumed wider than tall — and overwrites the
entity. A dimension-less 495 × 660 IR became 660 × 495 and scored IoU 0.60. Pinned in
`test_pipeline_reprojection.py`; the merge fix is a separate change.

**Known limit:** the silhouette check is scale-invariant. Aspect and shape, not scale.

### Next: the re-score, twice

The GPU box (`192.168.2.69`) went unreachable from this laptop during the session —
every port, including CPU-side PaddleOCR — so the re-score could not be run on HEAD.
When it is back, run `eval/run_stl_gate.py` on the five pairs **twice**:

    FACTORY_EDGE_SCORER=0   # scorer off — the report describes, nothing arbitrates
    FACTORY_EDGE_SCORER=1   # scorer on  — the ink arbitrates the two guessing branches

and compare per pair: resolved plate, `verify_report.reprojection.min_iou`, and which
branch (if any) the scorer changed. That gives the IoU distribution `MIN_VIEW_IOU` has to
be calibrated from, and the mask-quality evidence that decides whether the scorer earns
its default. Only after that: flip the gate to `hard`, and only at a threshold the
distribution supports — not 0.85 → 0.9 by intuition.

GPU note for that run: only the Qwen3.5-9B VLM on `:8009` is needed. The 26B genius on
`:8003` is optional for Factory (`FACTORY_QA_REQUIRED=0`) and can be released.

---

## Addendum — 2026-09-04 (later): the re-score ran, three times

The box came back. Three passes on HEAD, five pairs each, API restarted from the tree
before each so every pass ran exactly the code it claims:

| pass | config | score | what it isolates |
|---|---|---|---|
| A | scorer off | 0/5 | the shipped resolver + §6 report |
| B | `FACTORY_EDGE_SCORER=1` | 0/5 | whether the ink ever arbitrates |
| C | A + hole-centre fix (`b8e3b0ff`) | 0/5 | the verify defect the first pass exposed |

**The score did not move. Everything under it did.**

**The resolver fix holds on the real drawing.** `complex_drawing_1` resolves to
**495 × 660** in all three passes (`vlm` beats `extent_guess`); it was 991 × 911 before.

**§6 is live and it separates.** Front-view IoU on readable pages: the *correct* plate on
`complex_1` scores **0.78** (its CV outline is 13-cornered at aspect 0.83 against a true
0.75 — the mask, not the part, caps it); the wrong plates score **0.24** (`easy_1`, 72×54
vs 186×80), **0.59** (`normal_1`, 1150×765 vs 1150×600) and **0.62** (`normal_2`, 110×110
vs 220×761.6). On this sample a hard 0.85 would reject the one correct answer; the
advisory default was right, and a threshold near 0.7 is what the distribution suggests
— from n=4, which is not enough to flip the gate on.

**The scorer changed the resolved plate on 0/5.** Provenance decided every edge; the ink
was never asked. Off-by-default cost nothing and would have gained nothing here.

**Two blockers found and one closed.** (1) `tolerance._resolved_value` could not resolve
`hN.center.x/y`, so the ten *correct* hole-position callouts on `complex_1` were ten hard
`dimension_mismatch`es — any drawing that dimensions its holes was NO-CAD by
construction. Fixed test-first (`3f65be63` → `b8e3b0ff`), 528 kernel. (2) After that fix
pass C's `complex_1` still fails — because that run's VLM enumerated **152 holes** in a
4 × 38 grid stepping 20 mm to y = 760 on a 660-tall plate (pass A read 5). The runaway
loop pathology, ignoring `FEATURE_BUDGET=20`, which is a prompt instruction and not a
cap. Flagged, not fixed tonight: a deterministic post-cap belongs with the extraction
work.

**Passes were not comparable, and now they are.** Attempt 0 sent no seed, so three passes
read one drawing's holes three ways at temperature 0.1. Every Qwen9B attempt now carries
`seed = 1000 + attempt`, recorded as sent.

**`normaldrawing_2` was infrastructure.** Its zero-page reads in A and B are a PaddleOCR
`japan` engine on the box throwing `RuntimeError: could not execute a primitive` in the
text detector — first at 19:13 the previous evening after a run of 200s, 24 times since,
12 of its last 21 requests, intermittent per request (pass C got through), while the
separately cached `en` engine answered the same page. A cached predictor that broke once
and stayed broken. `0b6bd727` evicts such an engine and retries once (5 tests). Deploying
it means patching the box's checkout — a different fork, on Ansh's branch, with
`server.py` locally modified — and restarting his process. The patch is at
`/tmp/ocr-evict.patch` on the box and dry-run-applies cleanly; the action itself was
declined by the auto-mode classifier and is left for a human.

### Honest state per pair

| pair | resolved | §6 IoU | what stands in front |
|---|---|---|---|
| complex_1 | **495 × 660 × 6 — correct** | 0.78 | runaway hole enumeration (152 holes) |
| complex_2 | nothing | — | `multi_part_drawing`, no entities — extraction |
| easy_1 | 72 × 54 (wrong) | 0.24 | extraction; §6 flags it correctly |
| normal_1 | 1150 × 765 (height wrong) | 0.59 | extraction; §6 flags it correctly |
| normal_2 | intermittent OCR; 110 × 110 when read | 0.62 | box-side OCR engine, then extraction |

### Next

1. Deploy the OCR eviction on the box (human decision) and rerun `normal_2`.
2. Re-run the five with seeded attempts so passes are comparable; two runs of the same
   config should now be byte-identical per drawing — verify that first.
3. Cap runaway feature enumeration deterministically (extraction-side; not tonight).
4. With ≥10 readable pages scored, calibrate `MIN_VIEW_IOU` from the distribution.
