# FACTORY CAD — Phase 0 on the box: what the corpus says

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-05** · Status: **measured, partial** — the record-based half of Phase 0 ran;
the score-based half did not, because the corpus that arrived has no ground-truth solids.
Plan: `CAD-ARCHITECTURE-PLAN-2026-09-05.md` §4 Phase 0. Prior evidence: `STL-RESCORE-2026-09-04.md`.

---

## 0. BLUF

The box came back and this week's code is deployed on it. Phase 0 asked eight switches to
become numbers. Five of them now are.

The good news is narrow and real: **the JSON-schema grammar is enforced** by the serving
build, with zero schema violations across every VLM attempt, and the per-job switch override
that the whole A/B design rests on works end-to-end. The instrument is sound.

The rest is not the answer the plan expected:
**the two ink lanes that the whole evidence-first architecture rests on reach a minority of
real drawings.** Exact vector ink reaches 4 of 69 files. The raster ink face — the polygon
the §6 silhouette check is supposed to be measured against — is found on 21 of 69, and where
it is found it is usually not a clean part outline. On the remaining 48 files the pipeline
has no ink polygon at all and falls back to the contour lane the silhouette check was built
to replace.

That does not invalidate the architecture. It reorders it: **Phase 1's exit gate ("hard
silhouette gate live") is not reachable on this corpus**, because on 70 % of it there is
nothing to gate against. Phase 2 is not the next phase; it is the blocking one.

**What is NOT measured here:** any PASS/FAIL. This corpus is 69 drawings with no STLs, so
nothing in this document claims a part was read correctly. Accuracy remains at the
2026-09-04 verdict of 0/5 until ground-truth solids arrive.

---

## 1. What the box run actually was

| Plan step (§4 Phase 0) | Status |
|---|---|
| 1. Deploy the OCR engine eviction; re-run `normaldrawing_2` | eviction **deployed and live**; `normaldrawing_2` is one of the five STL pairs and is **not in this corpus** |
| 2. `phase0_ab.py` under four configs | **not run** — it pairs each drawing with the STL the customer machined; there are none |
| 3. Read the records: grammar, crops, binding, vector, IoU | **grammar, crops, binding and IoU read** on 6 drawings × 2 configs (§4); vector and ink read on all 69 (§2, §3) |
| 4. Verify 10 golden stubs; get 15–20 more pairs | **outstanding** — §7 of the plan, still the gate |

The box was found 23 commits behind with an uncommitted copy of the OCR orientation patch.
It is now at `82b6d369`, clean, with the dirty tree backed up to
`~/.shinrai/laptop-backups/pre-sync-20260905-ocr-dirty.tgz`. Nothing was lost: the working
copy's `_ocr_locked` is wrapped verbatim by HEAD's eviction retry.

**The corpus.** 69 customer PDFs in three tiers — 簡単 30 / 普通 26 / 複雑 13, 160 pages —
the same tier corpus the release gate uses. No STLs.

---

## 2. Vector ink reaches 4 files in 69

`vision/vector_pdf.py` shipped this week, default **on**, and §1.3 listed "which of the
customer PDFs are vector at all" as unmeasured. Every page of every file, scanned:

| tier | files | vector files | exact outline loop | vector pages |
|---|---|---|---|---|
| easy (簡単) | 30 | 3 (10 %) | 1 | 4 / 45 |
| standard (普通) | 26 | 1 (3 %) | 0 | 15 / 83 |
| complex (複雑) | 13 | **0** | 0 | 0 / 32 |
| **total** | **69** | **4 (5.8 %)** | **1** | **19 / 160** |

The four are real CAD exports, not email chrome — they carry `Φ3.4`, `⌀43 キリ`, and an
A/B/C/D drawing frame. One of them (`7349…`) is a 15-page vector sheet set, five parts in
three views each, which is the single richest exact-ink artefact in the corpus.

**Two consequences.** The exact-ink path is a bonus, not a foundation: it is worth keeping
for the sheets that have it and worth nothing on the complex tier. And where the ink *is*
exact, the outline **loop still does not chain** — 15 of 16 vector pages fall back to
`outline_bbox_fallback`, so the §6 sidecar receives the bbox's four corners. For a
rectangular plate that is the truth; for anything else it is a permissive mask that will
pass a wrong solid.

---

## 3. The raster ink face is found on 21 files in 69 — and the floor is cutting through the data

This is the lane that matters, since it carries the other 94 %. §1.3: "replayed on synthetic
sheets only". Pointed at the real pages (rendered at the pipeline's own 200 dpi):

| tier | files | any part face | ≥1 dimension line | **≥2 dimension lines** |
|---|---|---|---|---|
| easy | 30 | 11 (36 %) | 14 | 9 |
| standard | 26 | 6 (23 %) | 15 | 13 |
| complex | 13 | 4 (30 %) | 9 | 9 |
| **total** | **69** | **21 (30 %)** | **38 (55 %)** | **31 (45 %)** |

`≥2 dimension lines` is the ceiling on scale recovery: `bind_spans` needs a bound span to
give mm/px, and the extent needs two axes. **45 % is the ink lane's best case today.**

### 3.1 Why the face is refused

Not once did a page report `no_thick_ink`. Thick ink is found, components are built, and
then every candidate falls outside the band `[MIN_FACE_FRAC 0.012, MAX_FACE_FRAC 0.82]`.
Reproducing `part_face`'s own component pass on the 48 files that never found a face:

* **35 files have no usable candidate at all** — the largest enclosed component is ~0.0001
  of the page, i.e. a glyph counter. The thick outline does not enclose anything.
* **13 files have a candidate just under the floor** — 0.00054 to 0.0096, median 0.0029.

> **Corrected the same day.** These two figures came from an external re-implementation of
> the component pass that read only three pages per file. With the reason recorded inside
> `part_face` and every page read, the split is **28 encloses-nothing / 20 rejected-by-band**
> — and the 20 are an upper bound, not 20 recoverable files, because their median candidate
> sits close to glyph scale. See `PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md` §5.1.

Set against the faces that *were* accepted, whose area fractions run **0.0125** to 0.3025,
the picture is unambiguous: the 0.012 floor sits exactly on top of the real distribution.
The smallest accepted face is 0.0125; the largest rejected is 0.0096. That is a threshold
chosen on synthetic pages meeting a corpus it was not calibrated for.

But lowering the floor recovers 13 files at most. **The dominant failure — 35 of 48 — is
structural:** on a scan the outline strokes are broken and anti-aliased, the morphological
opening leaves gaps, and the page background floods through the part's interior, so no
enclosed face exists to find. The lane's premise ("the outline is the face the THICK lines
enclose") holds on clean synthetic ink and fails on scanned ink.

**What that owes.** The plan's §4 Phase 2 already owes deskew and diagonal segments. This
adds a larger one ahead of both — but **not** the stroke closure this paragraph originally
proposed. That hypothesis was tested on 2026-09-05 and refuted, along with two others; see
`PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md`. What the premise actually owes is recorded there.

### 3.2 The accepted faces are not clean outlines either

Of the 47 accepted faces, corner counts run 4 to 40, median **16**, and **32 of 47 have more
than 8 corners**. A plate's face should be 4. So even the 30 % that pass are mostly capturing
dimension lines and hatching along with the part, which is the same defect class that capped
the 2026-09-04 re-projection at IoU 0.78. Coverage of 30 % is therefore an upper bound on the
lane's usefulness, not a measure of it.

---

## 4. The VLM grammar is ENFORCED — and the switch-override instrument works

§1.3's first unmeasured item: "Whether the serving build enforces the grammar." It does.

Six drawings (two per tier), through the live API on the box, VLM = Qwen3.5-9B on llama.cpp
`b9967`, records read by `phase0_ab.py`'s own `grammar_verdict`:

| config | grammar verdict | VLM attempts | crops seen |
|---|---|---|---|
| base | **enforced 5**, no_vlm_attempt 1 | 1 each | 0 |
| crops (`FACTORY_VIEW_CROPS=1`) | **enforced 5**, no_vlm_attempt 1 | 1 each | 0 on 5, **3 on one** |

`enforced` means the attempt went out as `response_format: {"type":"json_schema", …}` and
came back with **zero `schema_violations`**. Not refused, not ignored. The bounded-array
grammar is real on this serving build, and no run needed the `json_object` fallback.

Two more verdicts fall out of the same two passes:

* **The per-job switch override works end-to-end.** `x-factory-switches` reached the job and
  changed its behaviour — `crops=3` appears on `easy_054` under the crops config and nowhere
  under base. Phase 0's instrument is sound; what it lacked was a corpus with answers.
* **Crops is a measured no-op on this sample.** Same verdicts, same plates, same IoUs. Not
  because crops fail to help but because **view segmentation found nothing to crop on 5 of 6
  drawings**. Before crops can be evaluated, `view_segment` has to fire. That is the same
  root as §3: the page structure is not being recovered from real scans.

### 4.1 What the six drawings did

| drawing | status | clarify | extent source |
|---|---|---|---|
| cplx_233 | needs_clarify | `complex_drawing` | — |
| cplx_669 | needs_clarify | `material`, `dimension_mismatch` | — |
| easy_054 | needs_clarify | `qa_missing_dimensions/angle/quantity` | — |
| easy_233 | needs_clarify | `hole_position` | — |
| std_013 | needs_clarify | `dimension_mismatch` | `vlm` |
| std_442 | needs_clarify | `form_only_no_drawing`, `no_entities` | — |

`std_442` is the pipeline behaving correctly: an order form with no drawable geometry
fast-paths without spending a VLM call. Zero false-ready across all six.

**The evidence ranks are not being exercised.** `metadata.extent_binding` is absent on all
six, and the one drawing that bound a plate at all bound it from `vlm` — not from
`ocr_callout` or `ink_span`, the rank-5 sources the architecture is built around. That is
§3's finding arriving from the other direction: with no ink face there are no dimension
bands, so nothing reaches the ranked resolver and the model's proposal is all that is left.

### 4.2 What this run cannot say

Four re-projection IoUs were recorded — 0.535, 0.5415, 0.5749, 0.5804 — a tight band, and
**every one of them is on a `needs_clarify` job**. There are no PASS rows, so the
distribution cannot separate PASS from FAIL and **`MIN_VIEW_IOU` cannot be calibrated from
it**. That is the behaviour the plan asked for: it "refuses to suggest a threshold when they
do not [separate]". For reference, 2026-09-04 put the one correct plate at 0.78 and the
wrong ones at 0.24 / 0.59 / 0.62 — this band sits among the wrong ones, which is consistent
with six drawings that all asked for clarification.

n = 6, one page each, no ground truth. The grammar verdict is solid because it is a property
of the serving path rather than of the sample. Everything else here is indicative.

---

## 5. Two defects found while getting there

### 5.1 The Factory VLM was billing GPU-hours for CPU inference

`ops/h200-start-qwen9b-8009.sh` put only `~/llamacpp` on `LD_LIBRARY_PATH`. `libggml-cuda.so`
links `libcudart` / `libcublas` / `libnccl`, which live in `~/cudalibs`, so the CUDA backend
**failed to load** and llama-server said one line about it —
`warning: no usable GPU found, --gpu-layers option will be ignored` — then served from CPU
**while still holding its `gpurun` allocation**. Measured: 57 tok/s prefill, 92 s to ingest
one drawing's 5 k-token prompt, against 0.17 s for a completion once the path was fixed.

Fixed in the launcher: `~/cudalibs` added to the path, and the health check now greps the log
for that warning and **exits 1** rather than let a run take sixty times longer in silence.
A GPU allocation that serves from CPU is the expensive failure mode — it bills the quota at
CPU speed — and it deserves to be loud.

### 5.2 `FACTORY_VISION_BACKEND`'s code default routes around the grammar

The first grammar pass came back `not_sent` on every drawing. That was not the product: the
ad-hoc API launcher had omitted `FACTORY_VISION_BACKEND`, and the **code** default in
`extract_sketch.vision_backend()` is `"gemma"`, which falls through to the generic one-shot
lane in `extract_sketch.py` — a lane that sends no `response_format` at all. The grammar is
wired only into `extract_sketch_qwen9b.py`.

Production compose sets `FACTORY_VISION_BACKEND: ${FACTORY_VISION_BACKEND:-qwen9b}`, so
deployed Factory is fine and this was a harness error, corrected and re-run (§4). It is
recorded because the failure is silent and the two defaults disagree: any environment that
runs the pipeline without compose — an eval harness, a dev box, a future Phase-0 run — gets
a lane with no grammar and a record that says `not_sent` rather than an error. Worth
considering whether the code default should be `qwen9b` too, or whether the one-shot lane
should record why it sent no grammar.

---

## 6. What this changes in the plan

1. **Phase 2 is the blocking phase, not the third one.** Its exit gate (outline polygon
   IoU ≥ 0.9) presumes a polygon; there is one on 30 % of real files, noisy on most of those.
   **Superseded in part on 2026-09-05:** the fix is not stroke closure — that and two other
   hypotheses were tested and refuted the same day. `PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md`
   has the evidence and what it leaves standing.
2. **Phase 1's exit gate is unreachable as written.** `FACTORY_REPROJECTION_GATE=hard` cannot
   go live while 70 % of drawings have no ink mask — a hard gate would fail them all, and an
   advisory gate on a contour mask is what 2026-09-04 already showed to be too weak.
3. **`MIN_FACE_FRAC` is a calibration item with a measured distribution now** (accepted
   ≥ 0.0125, rejected ≤ 0.0096) — but it is worth at most 13 files, so it is a tidy-up, not
   the fix. Do not flip it without the closure work, or it will admit noise on the 35.
4. **`FACTORY_VECTOR_PDF` stays on and stays a bonus.** It costs nothing and pays on 4 files.
   The `outline_bbox_fallback` on 15 of 16 vector pages is worth one look — exact ink that
   does not chain into a loop is a chaining defect, not a data problem.
5. **The STL corpus is still the gate for everything about accuracy.** §7 item 1 (15–20
   drawing + STL pairs) is unchanged and now blocks Phase 0's other half and all of Phase 1.
6. **`FACTORY_VLM_JSON_SCHEMA` can be considered settled at `json_schema`.** Enforced, no
   violations, no fallback. It is the one switch this run can close.
7. **Crops stays off, with the reason recorded** (plan §4 Phase 1 asks for exactly that):
   not "measured negative" but "not yet measurable — view segmentation does not fire".
   Re-test it after §3's closure work, not before.

### 6.1 A constraint the plan does not account for

The box meters GPU at **~90 GPU-h/week**, and **1.0 h remained** when this run started. The
plan's Phase-0 command is four configs over a pair corpus; at four configs × 69 drawings that
is 276 VLM jobs, which does not fit the budget even once. Phase 0 and Phase 4 (the 30B A/B)
both need to be sized against the remaining quota, checked with `gpurun --status` before
each run, and the cheap CPU-only measurements (§2, §3) should be taken first every time —
they answered more of Phase 0 than the GPU did, for nothing.

### 6.2 Switch scoreboard after this run

| switch | before | after |
|---|---|---|
| `FACTORY_VLM_JSON_SCHEMA` | unmeasured | **enforced** — settle at `json_schema` |
| `FACTORY_ALLOW_SWITCH_OVERRIDES` | unproven on the box | **works end-to-end** |
| `FACTORY_VIEW_CROPS` | unmeasured | **no-op on this sample** (segmentation does not fire) |
| `FACTORY_VECTOR_PDF` | unmeasured | reaches **4 / 69** files, 0 of complex |
| `FACTORY_INK_FACES` | synthetic only | face on **21 / 69**; floor cuts the distribution |
| `FACTORY_INK_DIMENSIONS` | synthetic only | ≥2 spans on **31 / 69** — the mm/px ceiling |
| `FACTORY_EXTENT_BINDING` | unmeasured | **no record on any of the 6** — nothing reaches it |
| `FACTORY_REPROJECTION_GATE` | advisory | **stays advisory** — no PASS rows to separate |
| `FACTORY_EUD`, `FACTORY_BEST_OF_N`, `FACTORY_CALLOUT_REREAD` | unmeasured | still unmeasured |

---

## 7. Reproducing this

Instruments and raw records are archived beside this document in
`docs/factory/phase0-2026-09-05/`.

Zero-GPU, from the laptop, against `cad_drawings/`:

* vector coverage, every page — `vector_survey2.py` → `vector_survey2.json`
* ink lane coverage and dimension spans — `ink_survey.py` → `ink_survey.json`
* why the face was refused, with the candidate distribution — `face_floor.py`

On the box, GPU: the API with `FACTORY_ALLOW_SWITCH_OVERRIDES=1` at
`~/factory-phase0/start-api.sh`, the VLM via `ops/h200-start-qwen9b-8009.sh`, and the
record-reading probe at `~/factory-phase0/grammar_probe.py`, which reuses `phase0_ab.py`'s
own `grammar_verdict` / `summarize_row` and leaves the verdict as `NO-TRUTH` rather than
inventing a score the corpus cannot support. Its two record sets are archived as
`grammar_probe_base.json` and `grammar_probe_crops.json`.

Check `gpurun --status` for remaining budget before starting the VLM, and confirm the
service is actually on the GPU (a one-token completion should return in well under a
second) before committing to a run — see §5.1.
