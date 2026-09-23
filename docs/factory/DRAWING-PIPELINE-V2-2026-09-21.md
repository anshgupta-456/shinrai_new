# FACTORY CAD — The Drawing Pipeline, diagnosed and rebuilt

Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
Date: **2026-09-21** · Branch `feat/linear8-pipeline` @ `0f364d7a` · Author: engineering session, all figures
measured on this machine on this date.

> **This document is self-contained.** It supersedes the stage layout in
> `DRAWING-PIPELINE-SPEC-2026-09-16.md` (whose §2 trust boundary survives, amended in §6 below) and absorbs
> `../superpowers/plans/2026-09-21-restore-sku-results-in-drawing-pipeline.md`.

---

## Contents

| § | |
|---|---|
| [**0**](#0-the-pipeline-we-are-building) | 🟦 **The pipeline we are building** — start here |
| [1](#1-executive-summary) | Executive summary |
| &nbsp;&nbsp;[1.1](#11-what-we-are-actually-doing--the-pipeline-as-an-accumulation) | 🟦 **What we are actually doing** — the brief chart |
| [2](#2-how-we-got-here) | How we got here |
| [3](#3-the-pipeline-today-and-where-it-breaks) | The pipeline today, and where it breaks |
| [4](#4-the-evidence) | The evidence — everything measured on 2026-09-21 |
| [5](#5-the-architecture-three-lanes-and-a-handshake) | The architecture — three lanes and a handshake |
| [6](#6-the-trust-boundary-amended) | The trust boundary, amended |
| [7](#7-the-v2-pipeline) | The v2 pipeline, stage by stage |
| &nbsp;&nbsp;[7.1](#71-everything-on-one-page--every-step-with-its-real-status) | 🟦 **Everything on one page** — every step, with its real status |
| [8](#8-worked-example-596-bin) | Worked example — 596-BIN, today vs v2 |
| [9](#9-cross-cutting-rules) | Cross-cutting rules |
| [10](#10-the-order-of-work) | The order of work |
| [11](#11-source-material) | Source material |
| [12](#12-appendix--reproductions) | Appendix — reproductions |

---

## 0. The pipeline we are building

**Eleven numbered steps. This is the target — what the pipeline does once the work in this document is
done.** Everything after this section explains why it has to change and how to get there.

Two steps are **new**: `BIND`, which ties a number that was read to a span that was measured, and `REPAIR`,
which fixes what verification catches instead of merely reporting it. Six existing steps gain something.
Three are untouched.

🟦 new step · 🟨 existing step, gains something · 🟩 unchanged

```mermaid
flowchart TB
  IN[/"<b>A CUSTOMER DRAWING</b> · pdf · fax · phone photo"/]:::io

  IN --> W1["<b>STEP 1 · RENDER</b> — make the pixels trustworthy<br/>———<br/>200 dpi · upright · square pixels · every preprocess variant<br/><i>unchanged — 69 files / 160 pages / 0 empty</i>"]:::keep

  W1 -->|"the same pixels"| W2
  W1 -->|"read two ways"| W3

  W2["<b>STEP 2 · READ</b> — what is WRITTEN on it · TEXT lane<br/>———<br/>3 engines × 24 treatments, voted, nothing pruned<br/>➕ <b>cache the read</b> — 650 s/page becomes a replay<br/>➕ <b>Qwen as a 4th reader</b> on rung 1, for Latin the JA engine garbles<br/><b>we get:</b> every string — <code>306</code> · <code>4-φ9</code> · <code>t3.2</code> · <code>曲げ</code>"]:::mod
  W3["<b>STEP 3 · MEASURE</b> — what is DRAWN on it · INK lane<br/>———<br/>~20 producers propose, an exact fit owns every number<br/>1) ➕ <b>mask the text</b> so kanji stop becoming holes<br/>2) ➕ <b>THE DIMENSION-SPAN PRODUCER</b> — the missing lane<br/>3) ➕ outline plausibility prior 4) ➕ cap the pools<br/><b>we get:</b> every coordinate and span, in pixels, with a residual"]:::new

  W2 --> W4
  W3 --> W4

  W4["<b>STEP 4 · ASSEMBLE</b> — one package, crop nothing<br/>———<br/>N parts across M pages · page notes reach every part<br/>➖ delete the 'two largest numbers' rule — step 6 owns that now<br/><b>we get:</b> one evidence package with an id on everything"]:::keep

  W4 --> W5["<b>STEP 5 · UNDERSTAND</b> — what it MEANS · UNDERSTAND lane<br/>———<br/>Qwen + the SKU engineering checklist<br/>➕ it may now report a value it <b>READ</b> — never a position<br/>➕ give it geometry it can tell apart, not 417 bare ids<br/><b>we get:</b> flat plate · <code>306</code> is the WIDTH · 2×φ4 + 1×φ5 · t2 · ×8"]:::mod

  W5 -->|"what it MEANS<br/>9 is the width"| W6
  W4 -->|"the EVIDENCE itself<br/>spans · outline · holes · ocr"| W6

  W6{{"<b>STEP 6 · BIND</b> — 🆕 NEW STEP · the keystone<br/>———<br/>① tie the READ number to the MEASURED span → <b>px_per_mm</b><br/>② convert the whole page to millimetres<br/>③ assign roles — width · height · thickness<br/>④ merge the three lanes by rank; drop nothing unrecorded<br/>⑤ cross-check every other span<br/><b>we get:</b> a metric page — and this is what does not exist today"}}:::new

  W6 --> W7["<b>STEP 7 · REPRESENT</b> — write it down as engineering<br/>———<br/>open IR · features · dimensions · relationships · constraints<br/><i>unchanged — nothing is discarded</i>"]:::keep
  W7 --> W8["<b>STEP 8 · BUILD</b> — make the actual solid<br/>———<br/>constraint solve → OCCT feature tree → unfold → standards<br/>➕ <b>total functions</b> — a phone number can no longer kill the job<br/><b>we get:</b> a solid and its flat blank"]:::mod
  W8 --> W9["<b>STEP 9 · VERIFY</b> — prove it matches the drawing<br/>———<br/>re-dimension every stated number · STEP round-trip · DFM<br/>➕ <b>no solid is an ERROR</b>, not a silent 'skipped'<br/><b>we get:</b> a pass, or a named failure"]:::mod

  W9 --> W10{"<b>STEP 10 · REPAIR</b> — 🆕 NEW STEP<br/>———<br/>seven operators, gated on the issue each one answers<br/>looped until verify passes or nothing improves<br/><b>rule:</b> a repair may not cost a body"}:::new

  W10 -->|"issues remain"| W8
  W10 -->|"clean, or no operator made progress"| W11

  W11["<b>STEP 11 · DELIVER</b> — what the shop actually uses<br/>———<br/>cam_records.json first · STEP · flat DXF · drawing · BOM · PMI<br/>➕ <b>always emits</b> — a best estimate, with every doubt named<br/><i>already works today</i>"]:::mod

  W11 --> OUT(["<b>A HUMAN APPROVES IT</b><br/>the only manufacturing authorisation"]):::io

  classDef keep fill:#0f3d20,stroke:#2e8b57,color:#e8f5e9
  classDef mod fill:#3d3a0f,stroke:#c9b000,color:#fffde7
  classDef new fill:#1e2a4a,stroke:#5a7ad8,color:#e8eaf6
  classDef io fill:#1a2a3a,stroke:#4a7ba7,color:#e3f2fd
```

**Steps 2 and 3 are the same pixels read two ways at the same time** — text and geometry — and they meet
again at step 4. That is not a decision; both always run.

**Step 6 takes two inputs, and the second one is easy to misread as a shortcut.** Step 5 does not pass the
evidence through — it returns *meaning only*, because its schema has no coordinate field. So BIND is handed
the semantics from step 5 (*"`9` is the width"*) **and, separately, the evidence from step 4** (*"that span
is N pixels"*). Neither half alone yields `px_per_mm`. This is the shape the code already has: `represent()`
reads `job["package"]` straight from ASSEMBLE and `job["features"]` from INTERPRET.

**Step 6 is the one that does not exist today.** Everything red in §3 is downstream of it.

| | step | what we are doing | state |
|---|---|---|---|
| 1 | **RENDER** | make the pixels trustworthy | unchanged |
| 2 | **READ** | find out what is *written* on it | + cache, + a 4th reader |
| 3 | **MEASURE** | find out what is *drawn* on it | + mask, **+ the span producer**, + prior, + cap |
| 4 | **ASSEMBLE** | one package, N parts across M pages, cropping nothing | − the two-largest rule |
| 5 | **UNDERSTAND** | work out what it *means* | + may report a value it read |
| 6 | **BIND** | **tie a read number to a measured span, and make the page metric** | 🆕 **new** |
| 7 | **REPRESENT** | write it down as engineering | unchanged |
| 8 | **BUILD** | make the solid and its flat pattern | + total functions |
| 9 | **VERIFY** | prove it against every stated dimension and shop rule | + no solid is an error |
| 10 | **REPAIR** | fix what verification caught | 🆕 **new** |
| 11 | **DELIVER** | hand over CAM records, STEP, DXF, BOM | + always emits |

Stage-by-stage detail is in [§7](#7-the-v2-pipeline); every box with its real implementation status is in
[§7.1](#71-everything-on-one-page--every-step-with-its-real-status).

---

## 1. Executive summary

**The pipeline builds nothing on real drawings, and the reason is one missing lane, not a hundred small bugs.**

A drawing arrives. Text is read well. Ink is measured. And then the two are never joined, because the
producer that turns a printed number into a measured span **does not exist** — it was deleted, and five
modules are still waiting for its output. Without it `px_per_mm` never resolves, so nothing on the page
becomes a millimetre, so no solid can be built, and Stage 8 reports `errors: []` because it never got
anything to check.

| | SKU reader (`a602e3b0`) | today (`0f364d7a`) |
|---|---|---|
| sheet-read accuracy | **6 / 10** | — |
| corpus verify scores | 1.0 · 1.0 · 0.9 · 0.9 · 0.9 · 0.65 · 0.55 · 0.55 | — |
| solids on real drawings | yes | **0 of 13 job runs** |
| a real drawing end to end | ~4 min | **12 min, then an unhandled crash** |
| unit gates | kernel 1543 · vision 947 · 0 failures | 602 pass · **1 fail** · 1 skipped |

**Three decisions come out of this document:**

1. **Do not rebuild the tree a third time.** `97c28535` already deleted 111 928 lines and rebuilt from
   scratch; the result reads fewer drawings than what it replaced. The work to close the gap is **~4 200
   lines ported by shape** from code that already existed and was already measured.
2. **Build the missing lane** — the dimension lane — and the handshake that uses it. That is the one change
   that turns "no solid" into "a solid".
3. **Amend the trust boundary** so the model may report a value it *read*, never a position it *estimated*.
   Founder-confirmed 2026-09-21. The measurement behind the original law (IoU ≈ 0) was about positions, and
   was being applied to printed text.

### 1.1 What we are actually doing — the pipeline as an accumulation

Strip away every module name and the job is one sentence: **turn a piece of paper into a solid a shop can
make, and be honest about the parts you are unsure of.** Each step adds one thing to a bundle that only
ever grows — nothing is cropped, nothing is thrown away, and every addition names where it came from.

Colour is the state **today**, in code.

```mermaid
flowchart TB
    P0[/"<b>A DRAWING</b><br/>a PDF · a fax · a phone photo of a napkin sketch"/]:::io
    P1["<b>＋ PAGES</b><br/>upright · 200 dpi · square pixels · every preprocess variant"]:::ok
    P2["<b>＋ EVERY STRING ON THE SHEET</b><br/>3 engines × 24 treatments, voted — <code>306</code> · <code>4-φ9</code> · <code>t3.2</code> · <code>曲げ</code>"]:::ok
    P3["<b>＋ EVERY MARK, IN PIXELS</b><br/>outline · holes · slots · typed lines · views · <b>dimension spans</b>"]:::part
    P4["<b>＋ WHAT IT MEANS</b><br/>flat plate · <i>this</i> number is the WIDTH · two φ4 and one φ5 · t2 · ×8"]:::part
    P5["<b>＋ A SCALE</b><br/>one read number tied to one measured span → <b>px_per_mm</b>"]:::gone
    P6["<b>＋ MILLIMETRES, EVERYWHERE</b><br/>every hole, slot and edge the ink found, now in mm"]:::gone
    P7["<b>＋ AN ENGINEERING IR</b><br/>features · dimensions · relationships · constraints · provenance"]:::starved
    P8["<b>＋ A SOLID</b><br/>constraint-solved · feature tree on OCCT · unfolded · toleranced"]:::starved
    P9["<b>＋ PROOF, OR A NAMED DEFECT</b><br/>re-dimensioned against every stated number · DFM · repaired"]:::broke
    P10["<b>＋ WHAT THE SHOP RECEIVES</b><br/>CAM records · STEP · flat DXF · drawing · BOM · PMI"]:::ok
    P11(["<b>A HUMAN APPROVES IT</b><br/>the only manufacturing authorisation"]):::io

    P0 --> P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> P7 --> P8 --> P9 --> P10 --> P11

    classDef ok fill:#0f3d20,stroke:#2e8b57,color:#e8f5e9
    classDef part fill:#3d3a0f,stroke:#c9b000,color:#fffde7
    classDef gone fill:#3a0f0f,stroke:#ff5252,color:#ffebee
    classDef starved fill:#2a2a3a,stroke:#7a7a9a,color:#e8eaf6
    classDef broke fill:#4a1212,stroke:#c62828,color:#ffebee
    classDef io fill:#1a2a3a,stroke:#4a7ba7,color:#e3f2fd
```

🟩 works today · 🟨 built, partly starved · 🟥 **does not exist** · ⬜ built, runs on nothing · 🟥 crashes

**Step 5 is the whole problem.** It does not exist, and 6 through 9 are all downstream of it. Note the
shape of the failure: the two ends are green. The pages are rendered well and the deliverables are all
written — `cam_records.json`, `model.step`, `flat.dxf`, `pmi.json`, `bom.json`, `parts.json`. **It is the
middle that is starved**, and the starvation has one source.

---

## 2. How we got here

There is no second branch to diff. `feat/spark-role-bind-sku-packs` sits at `a602e3b0`, which **is the
merge-base**; the current branch is 7 commits ahead of it.

```mermaid
gitGraph
    commit id: "a602e3b0" tag: "SKU reader — 6/10"
    commit id: "97c28535" type: REVERSE tag: "DELETE 585 files / 111,928 lines"
    commit id: "ffcd0bb1" tag: "linear8 Stage 0-1"
    commit id: "82b52801" tag: "drawing_pipeline, Stages 1-10"
    commit id: "d152c10c" tag: "restore SKU understanding"
    commit id: "6e604dde"
    commit id: "0626c333"
    commit id: "0f364d7a" tag: "today — 0 solids"
```

What `97c28535` removed, and what replaced it:

| deleted | files | lines | rebuilt as |
|---|---|---|---|
| `kernel/` | 225 | | `drawing_pipeline/{ir,cad}/` |
| `vision/` | 177 | | `drawing_pipeline/{semantic,geometry}/` |
| `eval/` | 82 | | — |
| `benchmark/` | 57 | | — |
| `api/` | 16 | | `drawing_pipeline/sidecar` |
| **total** | **585** | **111 928** | `drawing_pipeline` 221 + `linear8` 21 |

Much of the rebuild is genuinely better: the 24-rung × 3-engine consensus ladder with a per-engine profile,
the producer-pool-plus-exact-fit geometry design, the dual CadQuery/build123d feature tree that shares one
`_centres` reading with CAM and DXF, the named-function discipline. **None of that should be thrown away.**
What went wrong is narrower and is the subject of §3.

---

## 3. The pipeline today, and where it breaks

### 3.1 The flow as built

```mermaid
flowchart TB
    SRC[/"PDF or image"/]:::io --> S0

    S0["<b>S0 RENDER</b><br/>200 dpi upright pages<br/><i>works — 69 files / 160 pages / 0 empty</i>"]:::ok

    S0 --> S1["<b>S1 READ</b> · text lane<br/>24 treatments × 3 engines → consensus<br/><i>~650 s/page</i>"]:::slow
    S0 --> S2["<b>S2 MEASURE</b> · ink lane<br/>~20 producers → one pool<br/><i>~110 s/page</i>"]:::slow

    S1 --> S3["<b>S3 ASSEMBLE</b><br/>evidence package, ids minted"]:::ok
    S2 --> S3

    S3 --> S4["<b>S4 INTERPRET</b><br/>Qwen, reference-only"]:::bad
    S3 --> S6
    S4 --> S6["<b>S6 REPRESENT</b><br/>Engineering IR"]:::ok
    S6 --> S7["<b>S7 BUILD</b><br/>solve · standards · feature tree"]:::bad
    S7 --> S8["<b>S8 VERIFY</b><br/>five checks"]:::bad
    S8 --> S10["<b>S10 DELIVER</b><br/>STEP · STL · DXF · CAM · BOM"]:::ok
    S10 --> OUT[/"nothing"/]:::io

    classDef ok fill:#0f3d20,stroke:#2e8b57,color:#e8f5e9
    classDef bad fill:#4a1212,stroke:#c62828,color:#ffebee
    classDef slow fill:#4a3a0f,stroke:#c99a00,color:#fff8e1
    classDef io fill:#1a2a3a,stroke:#4a7ba7,color:#e3f2fd
```

### 3.2 The seven breaks, on the same flow

```mermaid
flowchart LR
    subgraph L1["S1 READ"]
        B1["<b>B1</b> ResultCache exists,<br/>no caller → 650 s every time"]:::brk
    end
    subgraph L2["S2 MEASURE"]
        B2["<b>B2</b> spans has NO producer<br/>→ px_per_mm = None"]:::crit
        B3["<b>B3</b> text mask computed,<br/>discarded → 1327 holes"]:::crit
        B4["<b>B4</b> page_fraction unused<br/>→ a logo is the outline"]:::brk
    end
    subgraph L4["S4 INTERPRET"]
        B5["<b>B5</b> schema forbids every<br/>value the model reads"]:::crit
        B6["<b>B6</b> payload = bare ids;<br/>wrong guesses deleted"]:::brk
    end
    subgraph L7["S7 BUILD"]
        B7["<b>B7</b> _band is partial<br/>→ a phone number kills the job"]:::crit
    end
    subgraph L8["S8-S10"]
        B8["<b>B8</b> no solid = 'skipped',<br/>not an error"]:::brk
        B9["<b>B9</b> no repair ladder"]:::brk
    end

    B2 --> R1(["nothing becomes<br/>millimetres"]):::res
    B5 --> R1
    B3 --> R2(["the IR is noise"]):::res
    B4 --> R2
    R1 --> R3(["<b>NO SOLID</b>"]):::out
    R2 --> R3
    B7 --> R4(["<b>NO OUTPUT AT ALL</b>"]):::out
    B8 --> R5(["and it reports<br/>errors: []"]):::out

    classDef crit fill:#4a1212,stroke:#c62828,color:#ffebee
    classDef brk fill:#4a3a0f,stroke:#c99a00,color:#fff8e1
    classDef res fill:#2a2a3a,stroke:#6a6a8a,color:#e8eaf6
    classDef out fill:#3a0f0f,stroke:#ff5252,color:#ffebee
```

### 3.3 The root cause, in one paragraph

`geometry/page.py`'s own docstring states the assumption the whole stage rests on:

> *"Millimetres are converted from `px_per_mm` when that exists; they are never taken from a nearby φ callout."*

Every hole in the pool is `diameter_mm = 2·radius_px / ppm`. Every aperture is `width_px / ppm`. **`ppm` is
`None` on essentially every sheet**, because `geometry/scale.py::read` can resolve it only from a printed
`尺度 1:N` token or from `_bind(spans, ocr_regions)` — and **`spans` has no producer**. It is threaded into
five consumers (`scale.read`, `links.measure`, `ordinate.measure`, `views.measure`, `page.measure`); both
call sites read `page.get("spans") or ()`; **nothing anywhere writes that key.**

The producer existed — `vision/engineering_parser/ink_dimensions.py`, 219 lines, deleted:

> *"A number on a drawing is not evidence about an edge until something ties it to the span it measures…
> A dimension line ties it by CONSTRUCTION: the thin line between two extension lines, with the number
> written on it, IS the span — in pixels. **One such binding gives millimetres per pixel**; every other
> span becomes a cross-check; and the line whose ends coincide with the outline's edges names the width or
> the height however large or small its number."*

In its place the current tree put `evidence/wire.py::_sized` — **the two largest plain numbers on the
page**, assigned by outline aspect. That is precisely the rule `dimension_binding.py` (497 lines, also
deleted) was written to kill:

> *"Pipeline A built a 991 × 911 plate for a 495 × 660 part because its rule was 'the two largest linears
> on the sheet are the outline'. They were not; they were somewhere else on the drawing."*

**A known-bad heuristic was re-implemented on top of the fix that had already replaced it.** Probed today
on the real NAM OCR rows, `_sized` returns **306 × 143** for a **306 × 50** plate.

### 3.4 The pattern behind all of it

The SKU tree recorded **nine** instances of an operator that was registered and unreachable. This tree adds
more, and they *are* the defects:

| # | built, tested, never reached |
|---|---|
| 10 | `runtime/cache.py::ResultCache` + `envelope.py::run_job` — no caller on the job path |
| 11 | **`spans`** — five consumers, **no producer at all** — ✅ closed in P3 |
| 12 | `outline.page_fraction` — computed on every candidate, never ranked on |
| 13 | `geometry/split` — a Fletcher–Kasturi text mask, computed and discarded |
| 14 | `geometry/freehand`'s **outline and holes** — the hand-drawn lane's geometry, read by nothing (M10) |
| 15–21 | the rest of the §7A spine — `run_job` · `fingerprint` · `canary_stamp` · `Canary` · `PlaneLease` · **`sanitize_ir`** · `carry_unknown`, found by the AST guard added in P1 |
| 22 | **`geometry/arrows`** — computed on every page, read by nothing. 334 arrowheads found on one CAD sheet and no consumer. Found in P5, now recorded in `span_report.arrow_confirmed` |
| 23 | **`binding.estimate_scale`'s `px_per_mm`** — `page.measure` resolves a scale inside `binding.bind` and then converts the holes with the OLD `scale_read` value, computed twelve lines earlier. The better answer reached the record and nothing else. Found in P5, closed by S5b ② |
| 24 | **`semantic/skills::BRIEFS` + `_render`** — a 23-entry brief table and the function that renders it, maintained, tested by nobody, and reaching the model never: `load()` reads the `.md` file and `_render` has no production caller. The briefs the model actually gets had drifted from the table — `dimensions.md` still said *"do not write millimetres"*. Found in P4; the `.md` files are the live artifact and were fixed there |
| 25 | **`ir/features::realizable`** — computed on every feature from `REALIZED_FEATURE_TYPES` and read by no module in the tree. Found in P5 while looking for the guard that keeps an unresolved feature out of the solid; there wasn't one, and `cad/features` now carries it explicitly |

That is not four coincidences. It is what happens when a large tree is written stage-by-stage against
fixtures and never run end to end on a real page — which is also how a 12-minute job dies on a phone number
with 602 unit tests green. **Every acceptance gate in §10 is a real drawing, never a fixture.**

---

## 4. The evidence

Plane at time of measurement: Paddle `:8829` and Unlimited-OCR `:9011` up on `192.168.30.206`;
**Qwen `:8009` went down mid-session**, so vision was checked against the team server `ai-ws`
(`shinrai` → `gemma-4-12B-it-fp8`, vLLM 0.28, strict `json_schema`, vision, ctx 8192).

### M1 — the model reads these sheets, and the SKU checklist measurably improves it

One shot on the real rendered `596-BIN` page 1 — a hand-drawn part on a fax order form. Ground truth from
the sheet: obround plate **9 wide × 30 tall**, **R4.5**, **φ4穴 / φ5穴 / φ4穴**, **真鍮 t2mm × 8枚**.

| field | naive prompt | + SKU checklist | truth |
|---|---|---|---|
| `part_family` | bent_sheet ❌ | **flat_plate** ✅ | flat_plate |
| `overall_height_mm` | 30 ✅ | 30 ✅ | 30 |
| `thickness_mm` | 2 ✅ | 2 ✅ | t2mm |
| φ5 hole | ✅ | ✅ | φ5穴 |
| φ4 holes | `4-φ4` count 4 ❌ | **count 2** ✅ | 2 |
| `corner_radius_mm` | — | **4.5** ✅ | R4.5 |
| `quantity` | — | **8** ✅ | 8枚 |
| `overall_width_mm` | 30 ❌ | 30 @1100 px · **9** @1500 px ✅ | 9 |

**7 / 7 correct at 1500 px, in 5.4 s and 1 939 prompt tokens, on a 12B general model that is not even the
production reader.** The current pipeline produces none of these fields for this page.

The three checklist rules that earned their keep: **family from what is DRAWN** · **`φD穴` is ONE hole and
穴 is never a count** · **width is the HORIZONTAL span and its sub-dimension chain must sum**.

### M2 — ≥1500 px on the long edge is a floor

Below it the overall span is read off the wrong axis. A full page costs ~1 900 tokens, so there is nothing
to save by shrinking it. `openai_compat` already sends the full-resolution PNG; keep it. (`0626c333`'s
"compact page" was about the JSON payload, not the pixels.)

### M3 — the pipeline crashes on a real drawing

`596-BIN` through `python -m drawing_pipeline` spent **12 minutes** in READ and died with an unhandled
`IndexError`, writing **no `ir.json`, no `verify_report`** — only the rastered page.

```
cad/standards.py:243  in _band      return hits[0]
IndexError: tuple index out of range
```

`_band` computes `hits = tuple(val for hi, val in table if nominal <= hi)` and returns `hits[0]`.
`ISO_2768_M` correctly stops at **4000 mm**, and `_SIZE = r"[φΦ∅]?\s*(?P<dia>\d+(?:\.\d+)?)"` matches *any*
number, with `_general` the catch-all every unmatched row falls into. Reproduced directly:

```
CRASH  '6904'        -> IndexError          OK  '2026' -> nominal_mm 2026.0, tolerance 2.0
CRASH  '0369043998'  -> IndexError          OK  '30'   -> nominal_mm 30.0,   tolerance 0.2
```

**596-BIN's fax header prints `0369043998`. A phone number kills the job.** Two riders: `'2026'` (the date)
does not crash — it silently becomes a 2026 mm toleranced feature; and **`isolate()` wraps only `read`**, so
Stages 6–10 have no isolation and one bad row destroys the document. §7A.4 says *"one failure is one empty
collection, recorded, never swallowed"* and it is applied in exactly one place.

### M4 — the result cache is unreachable

`runtime/cache.py::ResultCache` and `runtime/envelope.py::run_job` are complete and unit-tested
(`test_killed_run_resumes_identically`, `test_same_input_same_output`). **Neither `pipeline.py` nor
`job.py` imports them** — the only `runtime` module on the job path is `isolate`. `ladder_corpus.py` has
its own per-page resume, so the corpus *tool* is resumable and the product path is not.

### M5 — the read cost is multi-day

From `region_refiner.py`:

> *"Wall time per page is Unlimited-OCR's serialised work: 24 rungs × ~27 s at its generation cap = ~650 s,
> which is what a real page measures (625 s). No client-side packing or thread count changes that… Making
> the ladder corpus-feasible needs fewer UOCR rungs, a faster or replicated sidecar, or the acceptance of
> ~28 h for 160 pages."*

and from `ladder_corpus.py`, correcting it:

> *"THE '~28 HOURS' THIS FILE USED TO CLAIM WAS EXTRAPOLATED FROM TWO PAGES, AND BOTH WERE EASY ONES. A
> census of all 160 gives 31 017 ink clusters: median 78 a page, p90 277, max 13 090. Cost tracks clusters,
> so the real figure is **several days**."*

Neither engine parallelises (speed-up 1.0× at 2, 4 and 8 concurrent); the plane is single-slot. **MEASURE
adds ~110–129 s/page** on top, measured. A real page is ~13 minutes end to end.

### M6 — the ink lane never masks text, and it picked a logo as the part

`page.measure` run on the real `596-BIN` page — a sheet that draws **one obround plate with three holes**.
Run **twice**: once with no OCR regions, once with 39 regions formed from live Paddle ja+en (64 + 42 boxes,
47 ink clusters). **Identical on every pool**, which settles the obvious objection.

| pool | returned | on the sheet |
|---|---|---|
| `holes` | **1 327** | 3 |
| `slots` | 124 | 1 |
| `entities` | 1 918 | — |
| `typed_lines` | 1 668 | — |
| `corners` | 1 482 | — |
| `outline` | **121 × 60 px at `page_fraction` 0.0019** | the plate, ~10× larger |
| `scale` | **`{px_per_mm: None, source: None}`** | — |
| `links.dimension_span` | **0** — against 35 `leader_line`, 39 `proximity` | ~6 |

The first holes returned sit at (328, 586), (308, 583), (358, 586), (271, 585) with `radius_px` 73–78 —
circles fitted to the strokes of **株式会社かねよし**. The chosen outline is a 121 × 60 px ring at the
bottom centre: **the `bero` anvil logo.**

The last two rows turn §3.3 from an argument into an observation: with real OCR in hand and 39 regions
bound, `px_per_mm` is still `None` and the `dimension_span` bucket is **structurally empty**, beside 35
leader lines the same module found without difficulty.

Two structural causes:

* **`ocr_regions` never reaches the producers that need it.** `holes_measure(gray=gray)`,
  `slots_measure(page)` and `outline_measure` take the **raw page**; `ocr_regions` goes to `typing`,
  `ordinate`, `scale`, `links`, `annotations` and `views`.
* **The text mask is computed and thrown away.** `split_measure(page)` — a Fletcher–Kasturi text/graphics
  separation, the textbook algorithm for precisely this — runs at `geometry/page.py:248`, is stored at line
  306, and is **consumed by nothing**.

### M7 — the outline is chosen by a scale-free score

`outline.pick` is `max(score)` where `score = coverage / (1 + closure)` and coverage is
`area / minimum_rotated_rectangle_area` — *how rectangular the ring is*. **`page_fraction` is computed,
stored and never consulted.** The code says so deliberately:

> *"EVIDENCE, not a decision. A drawing's border frame is the largest ink structure on the sheet… measured
> 79.6 % of the page on 900-TN-YO p2… Recorded so the ledger can show it; §6.3 has no producer that tells a
> frame from a part yet."*

It guards the case it had in mind — a **frame at 79.6 %**. The opposite failure is unguarded, and a crisp
little logo at **0.19 %** beats an obround plate whose rounded ends cost it coverage.

### M8 — the suite is not green, and it is not deterministic

**602 passed · 1 failed · 1 skipped.** `test_goldens.py::test_golden_cad_ink_job_is_stable` **fails in the
full suite and passes alone** — order-dependent. `geometry/holes.py::_ransac` calls skimage `ransac` on the
unseeded global RNG, so the pipeline is not reproducible despite `test_same_input_same_output.py`.

### M9 — a SECOND job-killing crash, of the same class, in the sheet-metal path

`cad/k_factor.py::lookup` is `_band` again:

```python
hits = tuple(k for hi, k in rows if rt <= hi)
return hits[0]
```

The K-factor table's last row is `(99.0, 0.50)`, so **any R/T above 99 empties `hits` and raises**. `rt` is
`radius / thickness` in `cad/sheetmetal.py:41`; the division is guarded against a zero thickness but not
against a large ratio. A radius misread as `R120` on a `t1.0` sheet is R/T = 120. Proven end to end:

```
lookup(SPHC, rt=99.0)  -> k=0.5          sheetmetal(R120 bend on t1.0)
lookup(SPHC, rt=99.5)  -> CRASH IndexError   -> CRASH IndexError: tuple index out of range
lookup(SPHC, rt=120.0) -> CRASH IndexError
```

This matters more than `_band` did: it is on the **曲げ / sheet-metal** path, which is the core of what
this factory quotes. Both are one fix — *a lookup that runs off the end of a table returns "no row,
recorded", never `hits[0]`* — and P0 covers both.

### M10 — the lane built for hand-drawn sheets has its geometry thrown away

`geometry/freehand.py` (168 lines) exists, per the spec, because *"the geometry producers are calibrated
for CAD ink"* and `KS-452 is entirely freehand`. It returns four things. **Two are consumed and two are
not:**

| it produces | consumed by | |
|---|---|---|
| `sheet_style` | `evidence/builder.py:225` | ✅ |
| `quantity_boxes` | `ir/parts.py:89, 402` | ✅ |
| **`outline`** | *nothing* | ❌ |
| **`holes`** | *nothing* | ❌ |

`outline_pick` ranks `outline_candidates` — vector · heavy_ink · contour · regionprops · learned ·
attention — and **freehand is not among them**. The hole pool is `holes_measure` + edcircles + attention,
and freehand's dot/blob holes are not merged in. `freehand` is also absent from `REFERENCEABLE`, so even a
feature that tried to cite it would be deleted by `drop_unresolvable`. **Fourteenth registered-but-unreachable.**

Measured on the hand-drawn `596-BIN` page, the discarded answer is the better one:

| lane | outline it found | page fraction | |
|---|---|---|---|
| main ink lane — **used** | x[784,905] y[2023,2083] | 0.19 % | the **bero logo** |
| freehand lane — **discarded** | x[424,613] y[937,1337] | 1.93 % | **the part region** |

The drawn part sits at roughly x 490–570, y 1030–1265. The freehand stroke-graph outline encloses it; the
outline the pipeline actually used is a company logo at the foot of the page. It also correctly reports
`sheet_style: hand_drawn`.

**Honest limit:** freehand's raw holes are noisy for the same reason everything else is — 207 of them, many
sitting on the fax header at y≈19, because it too reads unmasked pixels. Wiring freehand in *before* the
text mask would not help. This is further evidence for the P2-before-everything ordering, not an argument
for a fifth producer.

### M11 — two things that are NOT broken, recorded so nobody re-audits them

* **`cad/cam.py::_derived`'s bare `next()` is safe.** Its dispatch table ends with `(True, lambda: "single")`,
  so the generator always yields. It reads like the `_band` bug and is not one.
* **The `{True: …, False: …}[expr]` idiom is sound across the tree.** All ~40 sites whose key is not an
  obvious comparison were checked individually: `marked`, `square`, `lone`, `usable` (×3), `keep`,
  `allowed`, `blocked`, `keep_going` are every one a real boolean, and `DRIVING`'s values are all `True`.
  The `_box` KeyError the source documents (`306.0 and 50.0` is `50.0`, not `True`) was a one-off, is
  fixed, and **has no siblings**.

---

## 5. The architecture — three lanes and a handshake

Each lane owns exactly what it is *measurably* good at. Nothing is assigned on principle.

```mermaid
flowchart TB
    N1[/"<b>STEP 1 · TAKE THE PAGE</b><br/>one drawing, upright, 200 dpi, square pixels"/]:::io

    N1 --> N2A
    N1 --> N2B
    N1 --> N2C

    N2A["<b>STEP 2a · READ IT</b> — the TEXT lane<br/>Paddle-ja · Paddle-en · UOCR · Qwen, voting<br/>———<br/><b>we get:</b> every string on the sheet<br/><code>306</code> · <code>4-φ9</code> · <code>t3.2</code> · <code>曲げ</code><br/><i>owns the strings · never a position</i>"]:::text
    N2B["<b>STEP 2b · MEASURE IT</b> — the INK lane<br/>contours · circles · lines · <b>dimension spans</b><br/>———<br/><b>we get:</b> every coordinate, in pixels,<br/>each from an exact fit with a residual<br/><i>owns coordinates · never what a number means</i>"]:::ink
    N2C["<b>STEP 2c · UNDERSTAND IT</b> — the UNDERSTAND lane<br/>Qwen + the SKU engineering checklist<br/>———<br/><b>we get:</b> flat plate · <code>306</code> is the WIDTH ·<br/>two φ4 and one φ5 · t2 · ×8<br/><i>owns meaning · never a coordinate</i>"]:::und

    N2A --> N3
    N2B --> N3
    N2C --> N3

    N3{{"<b>STEP 3 · THE HANDSHAKE</b><br/>tie the number that was READ<br/>to the span that was MEASURED"}}:::hs
    N3 --> N4["<b>STEP 4 · GET THE SCALE</b><br/>1840 px ÷ 306 mm = <b>px_per_mm 6.01</b><br/>every other span becomes a cross-check"]:::key
    N4 --> N5["<b>STEP 5 · MAKE THE PAGE METRIC</b><br/>every pixel the ink measured becomes a millimetre<br/>holes · slots · edges · centres"]:::key
    N5 --> N6[/"<b>STEP 6 · ENGINEERING IR → CAD</b>"/]:::io

    classDef text fill:#0f2a3d,stroke:#4a90c2,color:#e3f2fd
    classDef ink fill:#2a0f3d,stroke:#9a4ac2,color:#f3e5f5
    classDef und fill:#0f3d2a,stroke:#4ac28a,color:#e8f5e9
    classDef hs fill:#4a3a0f,stroke:#ffc400,color:#fff8e1
    classDef key fill:#3d2a0f,stroke:#ff9800,color:#fff3e0
    classDef io fill:#1a2a3a,stroke:#4a7ba7,color:#e3f2fd
```

**Steps 2a, 2b and 2c are the same page read three ways, at the same time** — that is why they share a
number. They are not alternatives and there is no choice between them; all three always run, and they meet
at step 3.

| lane | owns | never owns | evidence it is good at this |
|---|---|---|---|
| **TEXT** | the strings on the page | positions, meaning | 24-rung × 3-engine consensus with a per-engine profile |
| **INK** | every coordinate and span, in pixels | what a number means | exact fits with reportable error |
| **UNDERSTAND** | family · which number labels which edge · counts · callout→feature · notes | any coordinate | **7/7 on 596-BIN** (M1) |

### 5.1 The handshake — the keystone

```
   UNDERSTAND  ─────►  "306 is the OVERALL WIDTH"
                       (semantics: the model can see which
                        dimension line the number sits on)
                                   │
   TEXT        ─────►  "that region reads '306', consensus 22/24"
                                   │
   INK         ─────►  "the thin line between those two extension
                        lines spans 1840 px, and its ends coincide
                        with the outline's left and right edges"
                                   │
                                   ▼
                    px_per_mm = 1840 / 306 = 6.01
                                   │
        ┌──────────────────────────┼──────────────────────────┐
        ▼                          ▼                          ▼
  hole Ø 27 px               slot 178 × 44 px          the 30 mm span
  → Ø 4.49 mm                → 29.6 × 7.3 mm           measures 178 px
                                                        → 5.93 px/mm
                                                        → agrees 1.3 %
                                                        → CROSS-CHECK ✓
```

From that single number **every pixel measurement on the page becomes a millimetre** — through the
conversion `page.measure` is already written to perform and has never once been able to run. Every further
span becomes a **cross-check**, not a second guess: agreement means the page is self-consistent;
disagreement is a reportable defect rather than a silent wrong part.

**No lane can do this alone.** The model cannot measure 1840 px — that is the IoU ≈ 0 measurement behind the
trust law. The ink cannot know that 306 is the *width* and not a bolt spacing. This is why the answer is a
handshake, and not "let the model do more" or "let OpenCV do more".

### 5.2 The rank, when lanes disagree

Restored from the SKU tree, where these levels were calibrated:

```
operator 6  ›  ocr_callout = vlm = ink_span 5  ›  ocr_positioned = cv 4  ›  constraint_graph 3  ›  guess 1
```

Every value carries its rank and its source into the IR and the trace. **Disagreement is recorded, never
averaged.** Where the ink measured the same feature the model named, the ink's coordinate wins and the
model's value may not move it.

---

## 6. The trust boundary, amended

`DRAWING-PIPELINE-SPEC-2026-09-16.md` §2 states the law as:

> A model may propose a candidate and may direct attention. **It may never be the source of a number.**

backed by a real measurement: a VLM's own bbox scored **IoU ≈ 0** against known positions on this stack.

That measurement is about **positions estimated from pixels**. It was then applied to **numbers printed on
the drawing** — a different act. A `306` sitting on a dimension line is *text*, and transcribing it is
reading. §2's own first line already reads `PaddleOCR + Unlimited-OCR → recognised TEXT`.

> ### Amended law (founder-confirmed 2026-09-21)
> **The model may report a value it read. It may never report a position.**
> The drawing is the source of the number, not the model.

Qwen joins the TEXT lane as a fourth recogniser. This is independently justified: PaddleOCR-**japan** does
not read Latin, it **transliterates** it at high confidence (`"0.608"` → `"ō.608"`; ks452 `5φ穴` → `Ｓゃ穴`),
and an engineering drawing — almost entirely digits, Ø, R, t and material codes — is the worst possible
page for that engine.

`bbox`, `center`, `points`, `x`, `y`, `cx`, `cy`, `width_px`, `height_px`, `radius_px` **remain forbidden**
in the response schema and remain owned by the ink lane. **IoU ≈ 0 remains the reason.** A mutation test
proves the ban.

---

## 7. The v2 pipeline

Eleven stages, stage by stage. The **overview chart is at the top of this document**, in
[§0](#0-the-pipeline-we-are-building); this section is the detail behind each of its boxes, and
[§7.1](#71-everything-on-one-page--every-step-with-its-real-status) is every box with its real
implementation status.

### 7.1 Everything on one page — every step, with its real status

This is `DRAWING-PIPELINE-SPEC-2026-09-16.md` §12's *complete detailed flowchart* at the same granularity,
with two differences: the v2 additions are in it, and **every box is coloured by what the code actually
does today**, not by what the spec designed.

> **The most important thing this chart shows is how little is missing.** Every module the spec names
> exists as a file — all 44 of them, checked. Stage 9 already writes `cam_records.json`, `model.step`,
> `formed.step`, `flat.dxf`, `pmi.json`, `bom.json`, `parts.json`, `document.step`. There is one producer
> that does not exist, one stage that was never written, one repair ladder that was deleted, and a handful
> of wires that were never connected. **The pipeline is not half-built; it is unplugged in four places.**

🟩 wired and working · 🟨 built, starved of an input · ⬜ built, never called · 🟥 built, crashes or no-ops
· 🟦 **must be built or ported** · ➖ delete

```mermaid
flowchart TD
  SRC([DRAWING · pdf · png · jpg · webp]):::io --> R1

  subgraph ST1["1 RENDER · pixels, upright and square"]
    direction TB
    R1["render the PAGE at uniform 200 dpi · never the embedded image<br/>86% of scans have non-square pixels — resampled square here"]:::ok
    R1 --> R2["canonical upright · honour /Rotate · only 39% arrive upright"]:::ok
    R2 --> R3["page identity · page_id · page_number · dpi · native_dpi_x/y<br/>pixel_aspect_source · page_rotate · upright_applied"]:::ok
    R3 --> R4["vector path extraction · always runs · () for a raster · fires on 12%"]:::ok
    R4 --> R5["preprocess variants · original gray clahe denoised adaptive binary<br/>deskewed upscaled_3x + learned restoration ESRGAN/SwinIR"]:::ok
  end

  subgraph ST2["2 READ · the text lane · three engines must agree"]
    direction TB
    T1["OCR-A PaddleOCR · language=auto · orientations 0,90,270"]:::ok
    T2["OCR-B Unlimited-OCR · /v1/parse · grounding · bbox never fabricated"]:::ok
    T3["PDF text layer · exact text + exact boxes · a third SOURCE, not an engine"]:::ok
    TQ["🟦 OCR-C Qwen on rung 1 only<br/>PaddleOCR-japan TRANSLITERATES Latin at high confidence"]:::new
    T1 --> T4
    T2 --> T4
    T3 --> T4
    TQ --> T4
    T4["REGION FORMATION · union-find over pairwise-disjoint ink glyph clusters<br/>identity comes from the ink · no IoU threshold"]:::ok
    T4 --> T5["NORMALISE · full-width digits · Φ/φ/⌀/Ø → φ · ×/x · JA punctuation<br/>original_text + normalized_text + language kept"]:::ok
    T5 --> T6["TREATMENT GRID · 24 fixed treatments × 3 engines, every region, every time<br/>⚠ ~650 s/page — this is the iteration cost"]:::part
    T6 --> TC["🟦 ResultCache · cache_key exists, ResultCache exists, run_job exists<br/>NOTHING CALLS THEM · #10 unreachable · 650 s → replay"]:::new
    TC --> T7["coords.py · page ⇄ crop · the ONE conversion · round-trip tested to 1 px"]:::ok
    T7 --> T8["CONSENSUS · agreement 0..1 · agreement_support = agreed under N of 24<br/>settled_by + dissenting recorded · nothing pruned · final_bbox ink-snapped"]:::ok
  end
  R5 --> T1
  R5 --> T2
  R5 --> T3
  R5 --> TQ

  subgraph ST3["3 MEASURE · the ink lane · exact fits own every number"]
    direction TB
    M0["CLASSICAL · EDLines · EDCircles · FLD · Hough · contours · vector paths<br/>ink_faces thick-line face · hole symbols · regionprops"]:::ok
    M1["LEARNED · SAM/SAM2 · M-LSD · RT-DETR JIS symbols · PP-Structure layout<br/>handwriting + strike-through"]:::ok
    M1B["FREEHAND · stroke-graph outline · dot/blob holes Hough cannot see<br/>intent simplification · boxed quantity ×4"]:::ok
    M1C["COLOUR ANNOTATIONS · highlighter = emphasis · red = revision<br/>never merged into ink · never changes a number"]:::ok
    M2["ATTENTION · one fixed overlay pass · coarse regions only<br/>🟦 widen from holes to THE PART REGION"]:::part
    MK["🟦 TEXT MASK · split[graphics] → holes · slots · outline<br/>Fletcher–Kasturi is COMPUTED at page.py:248 and DISCARDED · #13"]:::new
    M0 --> M3
    M1 --> M3
    M1B --> M3
    M2 --> M3
    MK --> M3
    M3[/"ONE CANDIDATE POOL"/]:::ok
    M3 --> M4["EXACT FIT · Taubin sub-pixel circle · total-least-squares line<br/>line-vs-arc by lower residual · RMS residual = confidence · dedup"]:::ok
    M4 --> M5["OUTLINE · vector + heavy ink + contour + regionprops · Shapely · argmax<br/>🟨 scale-free score · page_fraction computed, NEVER RANKED ON · #12<br/>🟦 add the plausibility prior — a logo at 0.19% currently wins"]:::part
    M4 --> MS["🟦 <b>DIMENSION-SPAN PRODUCER</b> — port ink_dimensions 219 + ink_faces 392<br/>thin ink · long H/V kernels · a run is a dimension line when a<br/>perpendicular thin run touches EACH end — the extension lines<br/><b>#11 · five consumers, NO PRODUCER · this is the missing lane</b>"]:::new
    M4 --> M6["SCALE px_per_mm · spans + printed 尺度 1:3 · cross-checked<br/>🟥 ALWAYS None — measured on 596-BIN with live OCR bound"]:::broke
    M4 --> M7["HOLES · circles · slots · obrounds · px always · mm only with scale<br/>🟨 unmasked → 1327 holes on a 3-hole sheet"]:::part
    M4 --> M8["PRIMITIVES · typed lines outline/dimension/extension/centreline/hatch/leader<br/>components · ⬜ Fletcher–Kasturi split stored and never read"]:::part
    M4 --> M9["VIEWS · 第三角法/第一角法 · registration by shared axis · depth transfer<br/>🟨 starved of spans"]:::part
    M4 --> M10["SPATIAL · Shapely predicates · cKDTree · gap clustering · PCA symmetry<br/>same_radius · collinear · rectangular_arrangement — evidence, not patterns"]:::ok
    M4 --> M11["LINKS text↔geometry · dimension spans · traced leaders · proximity<br/>🟨 dimension_span = 0 always, beside 35 leaders found"]:::part
    MS -.->|"px spans"| M6
    MS -.->|"px spans"| M9
    MS -.->|"px spans"| M11
  end
  R5 --> M0
  R5 --> M1
  R5 --> MK
  M8 -. glyph clusters .-> T4

  subgraph ST4["4 ASSEMBLE · nothing is ever cropped"]
    direction TB
    A0["BUNDLE SEGMENTATION · a multi-page PDF is an RFQ bundle<br/>page_role cover_sheet / drawing / order_form / photo / email_print"]:::ok
    A0 --> A1["DOCUMENT-LEVEL package · one block per page<br/>every item: id · page_id · location · source · confidence · provenance"]:::ok
    A1 --> A2["PAGE NOTES are sheet-scoped · 穴は13φ · t3.2 · material row<br/>they reach EVERY part on that page — why nothing is cropped"]:::ok
    A2 --> A3["PARTS · N across M pages · union-find on what the DRAWING DRAWS<br/>labels ①② · ink connectivity · SHEET 1 OF 3 · quantity ×4 / 2枚"]:::ok
    A3 --> A4["a part is a LABELLING over evidence ids · re-labelling costs zero re-reads"]:::ok
    AX["✅ DELETED evidence/wire.py::_sized — 'the two largest numbers'<br/>returned 306 × 143 for a 306 × 50 plate · S5b owns this now"]:::ok
  end
  T8 --> A0
  M5 --> A1
  M6 --> A1
  M7 --> A1
  M9 --> A1
  M10 --> A1
  M11 --> A1
  M1C --> A1

  subgraph ST5["5 UNDERSTAND · the semantic lane · references, never coordinates"]
    direction TB
    Q1["Qwen + SKILLS · page image + consensus OCR + geometry + holes + scale + spatial"]:::ok
    Q1 --> Q2["21 skills · dimensions holes hole_patterns slots chamfers fillets<br/>counterbores countersinks threads tolerances views relationships<br/>manufacturing welding reference_dimensions handwriting title_block<br/>handedness 勝手違い ordinate flat_pattern 展開 japanese_engineering"]:::ok
    Q2 --> QS["✅ cad_extraction checklist · family from what is DRAWN<br/>φD穴 is ONE hole, 穴 is never a count · output discipline · SOFT/HARD<br/>⚠ it lives in the .md the model READS — BRIEFS/_render reach nothing, #24"]:::ok
    QS --> Q3["answers in IDS · geometry_refs + linked_ocr<br/>✅ and in READ VALUES, each stamped value_source='read'"]:::ok
    Q3 --> QV["✅ schema carries READ VALUES · value_mm diameter_mm thickness_mm<br/>pitch_mm pcd_mm count corner_radius_mm quantity · value_source='read'<br/>bbox/center/points/x/y STAY FORBIDDEN — IoU≈0 is still the reason"]:::ok
    QV --> QP["✅ payload = id + size + normalised centre over the CAPPED pool<br/>citable pools only · a wrong guess is now MARKED, never deleted"]:::ok
  end
  A4 --> Q1

  subgraph ST5B["5b BIND · BUILT 2026-09-22 · the centre of the design"]
    direction TB
    X1["✅ ① SCALE HANDSHAKE · dimension_binding ported into MEASURE<br/>a number belongs to the span whose BAND it sits in<br/>+ page-level: a READ value over the pixels the ink measured<br/><b>the answer on a sheet with zero spans — 596-BIN</b>"]:::ok
    X1 --> X2["✅ ② MILLIMETRES across the whole pool<br/>the line page.measure was written for and never executed · #23"]:::ok
    X2 --> X3["✅ ③ ROLES · width · height · thickness<br/>from the reader first, band position second, NEVER largest-number"]:::ok
    X3 --> X4["✅ ④ RANKED MERGE · operator 6 › ocr_callout=vlm=ink_span 5 ›<br/>ocr_positioned=cv 4 › constraint_graph 3 › guess 1<br/>a TIE does not move the field · mark_unresolved replaces the delete"]:::ok
    X4 --> XC["✅ ⑤ CROSS-CHECK · run BY resolve, not offered to a caller<br/>agreement = self-consistent · disagreement = a RECORDED DEFECT"]:::ok
  end
  QP --> X1
  M6 --> X1
  MS --> X1
  A4 --> X1

  subgraph ST6["6 REPRESENT · nothing is discarded"]
    direction TB
    I1["Engineering IR · SemanticFeature open feature_type<br/>SemanticDimension open dim_type + tolerance · extra=allow"]:::ok
    I1 --> I2["status proposed / verified / modified / rejected / added<br/>a feature outside REALIZED_FEATURE_TYPES survives as DATA"]:::ok
    I2 --> I3["RELATIONSHIPS + CONSTRAINTS · concentric tangent parallel<br/>symmetric equal aligned pattern"]:::ok
    I3 --> I4["(46) marked REFERENCE, never driving · struck-through marked<br/>handwritten corrections surfaced as corrections"]:::ok
  end
  XC --> I1

  subgraph ST7["7 BUILD · a real B-rep kernel"]
    direction TB
    B1["CONSTRAINT SOLVE · 2D GCS on scipy least_squares · ink = initial guess<br/>solve_residual_mm · max_point_move_mm · DOF_remaining"]:::ok
    B1 --> B2["FEATURE TREE on OCCT · CadQuery AND build123d, both always<br/>ordered add/cut from the SAME _centres cam.py and dxf.py read"]:::ok
    B2 --> B3["SHEET METAL · K-factor by material and R/T<br/>BA = π/180·A·(R+K·T) · unfold to the flat blank the laser cuts"]:::ok
    B3 --> B4["STANDARDS · ISO 286 fits · ISO 2768 / JIS B 0405 general<br/>ISO 261/965 threads · JIS キリ/リーマ<br/>🟥 _band returns hits[0] on an EMPTY tuple — a phone number kills the job"]:::broke
    B4 --> BF["🟦 TOTAL FUNCTIONS + business-text filter + isolate() on every stage<br/>TEL/FAX/〒/dates/page counters are not dimensions"]:::new
  end
  I4 --> B1

  subgraph ST8["8 VERIFY · prove it, do not gate on it"]
    direction TB
    V1["verify.py · topology · dimension consistency · hole count vs callouts<br/>off-outline geometry · demotes to 'proposed', never deletes"]:::ok
    V1 --> V2["BRepCheck_Analyzer · closed · manifold · no self-intersection<br/>🟨 skipped: no_solid"]:::part
    V2 --> V3["STEP ROUND-TRIP · export, re-import, compare volume · bbox · faces<br/>🟨 skipped: no_solid"]:::part
    V3 --> V4["RE-DIMENSION every stated dimension within resolved tolerance<br/>🟨 skipped: no_driving_dimensions — the strongest check, never run"]:::part
    V4 --> V5["mass properties · silhouette re-projection · unfold↔refold<br/>🟨 skipped: no_mass / no_unfold"]:::part
    V5 --> V6["DFM · min hole ≥ T · hole-edge ≥ 2T · hole-bend ≥ 2.5T+R<br/>flange ≥ 4T+R · bend relief · ⬜ runs from DELIVER, not from VERIFY"]:::unreach
    V6 --> VE["🟦 no solid is an ERROR, not 'skipped'<br/>today zero geometry returns errors: [] — L-018 in new clothes"]:::new
  end
  BF --> V1

  V9{"🟦 <b>9 REPAIR</b> — port cad_j_repair 1011 + perimeter_holes 257<br/>arc_to_chord · outline_exceeds_extent · self_crossing_outline<br/>bend_l_profile · dimension_match · perimeter_holes · hole_count<br/>ORDER MATTERS · a repair MAY NOT COST A BODY"}:::new
  VE --> V9
  V9 -->|"issues remain"| B1
  V9 -->|"clean, or no operator made progress"| D0

  subgraph ST9["9 DELIVER · always emitted"]
    direction TB
    D0["PRIMARY · cam_records.json · {primitive, XL/YL/dia, angle, count, pitch, offset}<br/>the shop's パターン作図 record set — the machine-checkable ground truth"]:::ok
    D1["PER PART · model.step AP242 · flat.dxf with bend lines on a BEND layer<br/>drawing.pdf · model.stl · preview.png · formed.step"]:::ok
    D2["PER DOCUMENT · bom.json with quantity · parts.json with union_evidence<br/>document.step = the NEST · pmi.json"]:::ok
    D3["verify_report · dfm findings · clarify items with BOTH readings<br/>readiness draft / review_required / quote_ready — DERIVED"]:::ok
    DE["🟦 ALWAYS EMIT · a best-estimate solid from whatever resolved,<br/>flagged, with every unproven thing named"]:::new
    D0 --> D1 --> D2 --> D3 --> DE
  end

  DE --> REV["operator reviews the result in the cockpit"]:::io
  REV --> HUM([HUMAN APPROVAL · the only manufacturing authorisation]):::io
  REV --> CHK["derived drawing vs the INPUT drawing · the loop closes here"]:::io
  REV -->|"corrects a dimension or a part label"| I1

  classDef ok fill:#0f3d20,stroke:#2e8b57,color:#e8f5e9
  classDef part fill:#3d3a0f,stroke:#c9b000,color:#fffde7
  classDef unreach fill:#2a2a3a,stroke:#7a7a9a,color:#e8eaf6
  classDef broke fill:#4a1212,stroke:#c62828,color:#ffebee
  classDef new fill:#1e2a4a,stroke:#5a7ad8,color:#e8eaf6
  classDef del fill:#3a1a2a,stroke:#b05a8a,color:#fce4ec
  classDef io fill:#1a2a3a,stroke:#4a7ba7,color:#e3f2fd
```

**How to read it.** Top to bottom, 1 → 9, exactly the spec's shape. The only forks are **RENDER → READ and
MEASURE** (the same pixels read two ways, rejoining at ASSEMBLE) and **MEASURE's producer pool** (many
proposers, one refiner). Neither is a decision. Four edges carry the design:

* **`M8 ⇢ T4`** — the glyph clusters found while measuring define READ's regions. Text and geometry are not
  two pipelines; the ink partitions both.
* **`M4` is the only path to a number.** Every producer — classical, learned, attention-directed — passes
  through the exact fit. Nothing reaches `A1` without a residual.
* **`MS ⇢ M6 / M9 / M11`** — the new span producer feeds the three consumers that have been running empty.
  **This is the repair.** Everything red or amber in ST3 and ST7–ST8 is downstream of that one dotted edge.
* **`REV → I1`** — operator corrections re-enter at REPRESENT, never at the top. The evidence is already
  extracted and is not re-read.

**Counting the blue boxes: eleven, when this chart was drawn on 2026-09-21.** One producer (`MS`), one
stage (`ST5B`), one repair ladder (`V9`), and eight wires. That was the distance between the chart and a
working pipeline.

> **What has closed since, and by whom.** `TC` · `MK` · `MS` in P0–P3 (committed, `22373b71`→`4b92ff63`).
> `QS` · `QV` · `QP` and the whole of `ST5B`, plus `AX`, on **2026-09-22** — this session. `V9` · `VE` ·
> `DE` · `BF` and the pool cap exist in the working tree from the concurrent lane and are **not yet
> committed**; they are not recoloured here, because a box on this chart claims the code was read and
> those were read only as far as *"it exists and it is wired"*. What remains genuinely blue is **`TQ`** —
> the Latin re-read rung — and the freehand geometry of **#14**.

**The nine verbs, unchanged from the spec — plus the one that was missing:**

> **RENDER** the pages upright and square · **READ** them with engines that must agree ·
> **MEASURE** the ink with every producer there is, letting an exact fit own every number ·
> **ASSEMBLE** one evidence package covering N parts across M pages, cropping nothing ·
> **UNDERSTAND** it with Qwen through engineering skills, in references and read values, never positions ·
> **⟶ BIND** a read number to a measured span, and make the whole page metric ⟵ ·
> **REPRESENT** it in an open IR where nothing is discarded ·
> **BUILD** the constrained solid and its flat pattern on a real B-rep kernel ·
> **VERIFY** it against every stated dimension and every manufacturing rule, and **REPAIR** what disagrees ·
> **DELIVER** the CAM record set the shop consumes — then STEP, flat DXF, a drawing and a BOM — for a human
> to approve.

BIND is the verb the spec never named, and its absence is the whole of §3.

---

### S0 INTAKE — unchanged
69 files / 160 pages / 0 empty / 69 s, with `upright_applied`, `page_numbers`, `image_paths`. Nothing to do.

### S1 READ — the text lane
Today: 24 treatments × {Paddle-ja, Paddle-en, UOCR}, consensus per region with a per-engine profile. Good
work; the consensus profile is worth keeping exactly as it is.

* **Add the `ResultCache` call** (M4), keyed on the `cache_key` that already exists — page content hash,
  treatment, engine, model version, table versions. A `ladder_corpus` per-page file is a valid cache
  source: its `results[]` rows already carry `id`, `final_bbox`, `text`, `consensus`, `agreement`,
  `treatments_run` — exactly `_ocr_row`'s shape.
* **Add Qwen as a fourth engine on the `t1_original` rung only** — one call, for the Latin-in-Japanese rows
  the JA engine transliterates. It enters the same consensus vote; it does not outrank it.
* **Do not add rungs.** M5 is the budget.

### S2 INK — the geometry lane
Today: ~20 named producers into one pool, each candidate refined by an exact fit, deduped by lowest
residual, with `sources` and `model_only` recorded. The *design* is right; the *wiring* has four holes, and
together they are why this lane returns 1 327 holes and a company logo.

**Take these four in order — each one removes work from the next.**

1. **Mask the text.** `split_measure` already computes the Fletcher–Kasturi separation and it is discarded.
   Feed `split["graphics"]` to `holes_measure`, `slots_measure` and `outline_measure`. Keep the unmasked
   pass as a recorded second opinion; do not delete it. *One line, and the largest single win in the stage.*
2. **The dimension-span producer — the missing block.** Port `ink_dimensions.py` (219): separate thin ink
   from thick by JIS line weight (`ink_faces.py`, 392), open with a long horizontal kernel for horizontal
   thin runs and a long vertical kernel for vertical ones, and call a run a *dimension line* when a
   perpendicular thin run touches **each** of its ends — those are the extension lines. Text, arrowheads and
   hatching are shorter than the kernel or not axis-aligned; a centre line crosses in the middle, not at the
   ends; a leader has one free end. Output: measured spans in page pixels. **It reads no numbers.** Emit
   into `page["spans"]`, which five consumers are already waiting for.
   *Stated recall limit, not a wrong answer:* diagonal and angular dimensions, broken-line (ANSI) styles,
   and dimensions shorter than the kernel are not found.
3. **Give the outline a plausibility prior.** `pick`'s score is scale-free, so it has neither floor nor
   ceiling: a frame at 79.6 % and a logo at 0.19 % both beat a real part that is less rectangular.
   `page_fraction` is already on every candidate — consult it. Pair with S4's attention, the only lane that
   can *see* which region is the part.
4. **The cap.** Port `feature_cap.py` (514): merge duplicates, drop entries off the outline, cap counts
   against `n-φ` callouts, record every removal with its reason.
5. **Wire the freehand lane's geometry in** (M10). `geometry/freehand.py` already produces a stroke-graph
   outline and dot/blob holes for hand-drawn sheets, and only its `sheet_style` and `quantity_boxes` are
   read. Add its outline to `outline_candidates` and its holes to the pool, and add `freehand` to
   `REFERENCEABLE`. **Do this after the mask, not before** — its raw holes are as noisy as everyone
   else's for the same reason. On 596-BIN its outline lands on the part while the main lane picks a logo.

> **Why the order matters:** masking removes the text-derived candidates; the span producer *claims* the
> dimension lines and leaders so they leave the aperture pool by construction; the outline prior removes the
> logo; only what survives all three needs capping. **Cap first and you are thresholding noise you could
> have deleted by structure.**

### S3 ASSEMBLE — unchanged, minus one deletion
Evidence package, ids minted, roles classified from text, unresolvable links dropped. Keep.
**Delete `evidence/wire.py::_sized`** — the two-largest-numbers rule. S5 now owns that question, correctly.

### S4 UNDERSTAND — the semantic lane, with value authority
> **✅ 1–4 BUILT 2026-09-22 · ⬜ 5 (attention) NOT BUILT.** Before: coordinate-free, reference-only,
> schema-constrained to `{feature_type, role, count, geometry_refs, linked_ocr, confidence}` with
> `diameter_mm` explicitly forbidden, and handed a payload of bare ids.

1. **The schema carries read values.** Add `value_mm`, `diameter_mm`, `thickness_mm`, `pitch_mm`, `pcd_mm`,
   `count`, `corner_radius_mm`, `quantity` — each stamped `value_source: "read"` and, where one exists, the
   `linked_ocr` id it came from. Coordinate-shaped keys stay forbidden (§6).
2. **The SKU skill.** Port the reading checklist from `cad_extraction.md` (263) — JA symbol table,
   detect-first-then-classify, part-family decision, the SOFT/HARD clarify split, OUTPUT DISCIPLINE rule 5 —
   minus every instruction to emit a `center`, `corner`, `points` or bbox. Measured worth: **+3 correct
   fields** (M1).
3. **Give it something to cite.** `_compact` sends `geometry: {slots:[{id},{id},…]}`. Send id + size +
   normalised centre, over the **capped** pool. Citing 417 identity-less ids is guessing, and
   `drop_unresolvable` then deletes every wrong guess.
4. **It always runs**, on every drawing page. No confidence gate, no `should_run`, no fallback-only. The SKU
   tree's own last correction (*"VLM always looks"*, 2026-09-14) removed exactly such a gate.
5. **It directs attention to the part.** The model is the only lane that can see that the anvil at the foot
   of the sheet is a logo and the obround above it is the part. Ask for a coarse region — a quadrant or a
   normalised band, **never a coordinate** — and pass it to `outline_measure` as a prior. Squarely inside
   §6 and inside §2's original wording (*"may direct attention"*). The mechanism exists:
   `geometry/learned/attention.py::look` asks the vision URL where to look and `apply` crops and
   re-measures, with a `DROP` set that strips every number from the reply. It is wired for holes; widen it.

### S5 BIND — new, and the centre of the design
> **✅ BUILT 2026-09-22** as `drawing_pipeline/bind/` — a real stage between INTERPRET and REPRESENT, so
> the spine is ten. Before, this work was scattered across four modules and each did it wrongly:
> `wire.py::_sized` (two largest numbers), `scale.py` (starved of spans), `ir/features.py::_params`
> (carries only measured mm), `represent.py::_link_dims` (needs a role nobody assigns).

One stage, four jobs, in order:

| | job | how |
|---|---|---|
| ① | **Scale** | the handshake of §5.1. Port `dimension_binding.py` (497): a number belongs to the span whose **band** it sits in — the overall width sits in the band directly above or below the outline, centred on it; the height in the band left or right. Magnitude is the tie-break *inside* a band, never the rule. Combine with S4's role statement and S2's spans → `px_per_mm` with `source` and `confidence`. Every other span becomes a cross-check; disagreement above tolerance is a recorded defect. |
| ② | **Millimetres** | apply `px_per_mm` across the whole S2 pool. This is the line `page.measure` was written for and has never executed. |
| ③ | **Roles** | stamp `width` / `height` / `thickness` onto the dimension rows — from S4's statement first, from band position second, **never** from "largest number". |
| ④ | **Merge, ranked** | join the three lanes by §5.2. `drop_unresolvable` becomes `mark_unresolved`: a feature whose refs do not resolve keeps its own values and carries `resolved: false` + `unresolved_refs`. Nothing a reader produced disappears without a recorded reason. (`builder.py`'s *link* features keep `drop_unresolvable` — a link between two ids that do not exist is not a reading.) |

### S6 REPRESENT — unchanged, finally fed
Features, dimensions, relationships, constraints. `_link_dims` keeps its `ROLE_PARAMS` mapping and now
receives roles. No change beyond consuming `mark_unresolved`'s output.

### S7 BUILD — one class of fix
Solve → standards → sheetmetal → feature tree → solids on both emitters. The feature tree is good work: ops
applied in order, from the same `_centres` that `cam.py` and `dxf.py` read, so the solid, the CAM record and
the flat pattern cannot disagree about where a hole is.

* **`cad/standards.py::_band` must be total** — out of table range is *no tolerance row, recorded*, never
  `hits[0]` (M3).
* **Business text is refused before `standards` sees it** — TEL/FAX/〒/mobile/dates/page counters/drawing
  numbers are not dimensions. That is the SKU checklist's rule 2/3 and it has no home in this tree.
* **Cap a plausible nominal** and record anything above it rather than modelling it. `2026` becoming a
  2026 mm toleranced feature is the same fault, not raising.

### S8 VERIFY — one rule change
Five checks always run. **A job with no solid raises `no_solid` as an ERROR, not a `skipped`.** Today zero
geometry returns `errors: []`, `status: proposed` — **L-018** in new clothes, and why this regression never
tripped an alarm.

### S9 REPAIR — new
Port `cad_j_repair.py` (1 011): `arc_to_chord` · `outline_exceeds_extent` · `self_crossing_outline` ·
`bend_l_profile` · `dimension_match` · `perimeter_holes` · `hole_count`, each gated on its own issue codes,
looped until verify passes or no operator makes progress. **Keep the ordering comments** — they encode real
findings (`outline_exceeds_extent` before rebuild-from-extent, because re-seating keeps arcs the rebuild
throws away; `perimeter_holes` before `hole_count`, because a chain-located position beats a row).

Also port `perimeter_holes.py` (257): where the sheet *states* a chain (`74 | 80 | 80 | 74`) and
`detect_circles` returned `raw_count: 0`, place the holes from the statement — **and place nothing unless
the chain reproduces the stated count exactly. The count is the guard.**

Two rules this stage needs that a single part never does:

* **A repair may not cost a body.** Every operator was written for one part; turned loose on four laid out
  side by side, the cheapest way to answer a complaint about part three is to stop having part three — and a
  score-based gate would approve it.
* **Reached from one funnel**, between S8 and S10, on every route including a joined document. The SKU tree
  logged *nine* registered-but-unreachable operators and this tree has already added four. Do not inherit
  the pattern.

### S10 DELIVER — one rule
STEP, STL, DXF, CAM records, BOM, preview. Already works.
**Always emit.** A best-estimate solid is produced from whatever width/height/thickness resolved — including
S4's read values when the ink supplied none — carrying a `best_estimate` flag and the explicit list of what
is unproven. *FACTORY produces a model and flags its defects for the human; it does not refuse.*

---

## 8. Worked example — 596-BIN

One page of a `bero iron works` fax order form. Hand-drawn. **Ground truth:** obround plate **9 × 30**,
**R4.5**, three holes — **φ4穴 / φ5穴 / φ4穴** at 4.5 / 10.5 / 10.5 / 4.5 down the centre — **真鍮 t2mm × 8枚**.

```
                         TODAY                                    v2
  ─────────────────────────────────────────  ──────────────────────────────────────────
  S1 READ      12 min, rows recovered         12 min first time, ~0 s thereafter
  S2 INK       1327 "holes"  (3 real)         text masked → the 3 real circles
               124 "slots"   (1 real)         spans claimed → the dimension lines leave
               outline = the bero logo        outline prior + attention → the plate
               scale px_per_mm = None         SPAN 1840 px ⟷ "9"  →  px_per_mm
               links.dimension_span = 0       6 spans, 5 cross-checks
  S4 UNDERSTAND  "hole", "slot" — no values   flat_plate · 9 × 30 · t2 · R4.5 · ×8
                                              φ4×2 · φ5×1              ← measured 7/7
  S5 BIND      (does not exist)               9 = width, 30 = height, 2 = thickness
                                              every px in the pool → mm
  S7 BUILD     IndexError on '0369043998'     obround 9 × 30 × 2, three holes
  S8 VERIFY    never reached                  redimension ✓ · mass ✓ · topology ✓
  S10 DELIVER  nothing on disk                STEP · STL · DXF · CAM · BOM
```

Two details from this sheet worth carrying into the design:

* **`φ5穴` is a diameter, not a count of five.** Reading it as a count once put a warning on a correct
  drawing (596-BIN 1.0 → 0.9 → 1.0). The SKU checklist rule that fixes it — *穴 means HOLE, it is never a
  count* — was measured today to change `4-φ4 count 4` into `φ4穴 count 2`.
* **The whole page is 1 939 tokens** at the 1500 px floor. There is no tension between "show the model the
  page" and "keep the payload small".

---

## 9. Cross-cutting rules

| rule | why |
|---|---|
| **Total functions on user data.** No partial function may see an OCR row. | A phone number killed a 12-minute job (M3) |
| **`isolate()` on every stage**, not only `read`. | §7A.4 says "one failure is one empty collection"; it is applied in one place |
| **Every value carries `source` + `rank` + the id it came from.** | Disagreement must be readable |
| **Determinism.** Seed the skimage RANSAC in `holes.py::_ransac`. | A golden fails in-suite and passes alone (M8) |
| **No silent cap.** Anything dropped is recorded with a reason. | 1 327 holes became "features" with no ledger |
| **Nothing is measured on a shared plane.** Serial only. | Single-slot; a parallel job takes it down with zero tunnel drops |
| **Never compare bare verify scores.** Record OCR yield beside every score; compare geometry. | **L-018** — reading *less* scores *higher* |
| **Every acceptance gate is a real drawing.** | 602 unit tests were green while the job died on page 1 |

---

## 10. The order of work

```mermaid
flowchart LR
    P0["<b>P0</b> make a job finish<br/><i>~1 h</i>"]:::a --> P1["<b>P1</b> cache the read<br/><i>~1 h</i>"]:::a
    P1 --> P2["<b>P2</b> mask text +<br/>outline prior<br/><i>~2 h, 0 ports</i>"]:::b
    P2 --> P3["<b>P3</b> SPANS +<br/>handshake<br/><i>port 1108</i>"]:::c
    P3 --> P4["<b>P4</b> value schema<br/>+ SKU skill<br/><i>port 746</i>"]:::c
    P4 --> P5["<b>P5</b> roles +<br/>ranked merge"]:::c
    P5 --> P6["<b>P6</b> cap · repair ·<br/>always-emit<br/><i>port 1782</i>"]:::c
    P6 --> P7["<b>P7</b> measure<br/>10 drawings"]:::d

    classDef a fill:#4a1212,stroke:#c62828,color:#ffebee
    classDef b fill:#3d2a0f,stroke:#ff9800,color:#fff3e0
    classDef c fill:#1e2a4a,stroke:#5a7ad8,color:#e8eaf6
    classDef d fill:#0f3d20,stroke:#2e8b57,color:#e8f5e9
```

| | work | why here | **gate — a real drawing** | size |
|---|---|---|---|---|
| **P0** ✅ | `_band` **and `k_factor.lookup`** total · `_fit` pair guard · business-text filter · `isolate()` on all nine stages · RANSAC seeded | two separate crashes kill a job outright — a phone number (M3) and an R/T over 99 on a bend (M9) | `596-BIN` produces an `ir.json` and a `verify_report.json`; a R120-on-t1 bend does not raise | ~1 h |
| **P1** ✅ | call the `ResultCache` that already exists · AST reachability guard over the whole §7A spine | converts a 650 s/page loop into a replay; nothing below can be iterated without it (M4, M5) | **596-BIN 724 s → 133 s, IR byte-identical** | ~1 h |
| **P2** ✅◐ | mask the text · outline `page_fraction` prior | the logo stops being the part (M7 ✅); the noise is reduced but not removed (M6 ◐ — needs the cap) | **`596-BIN` outline is the plate**; slots 124→83, holes 1327→1090 | ~2 h, **no ports** |
| **P3** ✅◐ | **span producer** + the handshake wired | **the missing lane.** `spans` has a producer; `scale` and `links` are fed | **`px_per_mm` resolves on real CAD pages** (97.0 / 0.037) and the cross-check flags both as wrong — the binding needs S5 ① | ported 219 + 392 |
| **P4** ✅◐ | value schema · SKU skill · sized payload · ~~attention~~ | de-risked — the read is already 7/7 (M1) | the schema, the brief and the payload all carry it; **the `9 × 30 × t2` end-to-end run is UNMEASURED** — no model plane this session | ported 263; **attention not widened** |
| **P5** ✅ | roles · ranked merge · delete `_sized` · **BIND as a stage** | 306 × 143 stops happening | unit-gated, 14 mutants red; **a solid on the easy tier is unmeasured** | — |
| **P6** | cap · `no_solid` error · repair ladder · always-emit · seed RNG | noise capped, wrong geometry repaired, nothing ships silently empty | 10-drawing set, suite green twice | port 514 + 1011 + 257 |
| **P7** | measure | the number that says whether any of this worked | geometry + OCR yield vs the SKU baseline | — |

> **P0 LANDED 2026-09-21.** `596-BIN` — the drawing that died at twelve minutes writing nothing —
> now runs to completion and writes `ir.json` (527 KB), `verify_report.json`, `cam_records.json`,
> `flat.dxf`, `bom.json`, `parts.json` and `pmi.json`, at `readiness: review_required`,
> `quote_ready: false`. Suite **648 passed / 0 failed**, green twice (was 602 + 1 failing); six
> mutants proven red, two of which survived the first sweep and exposed untested fixes.
>
> **The geometry is exactly as wrong as before, and that is the correct outcome.** The IR still holds
> 124 noise slots, one dimension and no sized feature; all five verify checks still say `skipped`; and
> `cam_records.json` is 125 obrounds with `XL: 0.0, YL: 0.0` — well-formed, delivered, and meaningless,
> because without `px_per_mm` nothing on the page has a millimetre. P0 bought a job that finishes and a
> suite that can be trusted. **P2 and P3 are what make the answer right.**

> **P1 LANDED 2026-09-21.** `pipeline.read` now calls the `ResultCache` that was written for it and never
> used. Measured on `596-BIN`, same drawing twice, live plane:
>
> | | wall | |
> |---|---|---|
> | first run | **724 s** | the read is paid |
> | second run | **133 s** | the read is replayed |
> | | **5.4× · IR byte-identical** | 126 features both runs |
>
> A replayed read is *type*-identical too, not merely equal: JSON has one sequence type and this pipeline
> has two, so a naive replay would hand downstream stages lists where a fresh read hands them tuples. §7A.1
> asks for a rerun that is byte-identical, and "identical unless cached" is not that.
>
> **MEASURE is now the bottleneck**, at ~110 s of the remaining 133 s. Two minutes a drawing is a working
> loop where twelve was not, and the next saving is a MEASURE cache on the same key — deliberately not done
> here, because P2 changes what MEASURE produces and caching it first would cache the wrong answer.
>
> 🔍 **The guard that would have caught this found six more.** The registry scan only covered modules with a
> `FUNCTIONS` table, and `runtime/` has none — which is exactly how `ResultCache` sat complete, tested and
> uncalled. An AST-based reachability test now covers the whole §7A spine and reports **`run_job`,
> `fingerprint`, `canary_stamp`, `Canary`, `PlaneLease`, `sanitize_ir` and `carry_unknown` as unreached**.
> Each is now an explicit, reasoned entry in `RUNTIME_UNREACHED` rather than an accident, and the list can
> only shrink quietly. **`sanitize_ir` is a real gap, not a deferred feature:** its own docstring is "No NaN
> or infinity may enter the IR", nothing enforces it, and `deliver` serialises with `allow_nan=False` — so
> one NaN is a failed write rather than a caught defect.
>
> A text search is the wrong instrument for this and the first version of the guard proved it: it passed
> `run_job` on the strength of a sentence in this repair's own module docstring.

> **P2 LANDED 2026-09-21 — one objective met in full, one partly, and the reason measured.**
>
> | | before | after | |
> |---|---|---|---|
> | outline chosen on `596-BIN` | the `bero` **logo** at x784-905 y2023-2083 | **x424-613 y937-1337** | ✅ the plate, exactly |
> | slots | 124 | **83** | ◐ −33 % |
> | holes | 1327 | **1090** | ◐ −18 % |
> | features in the IR | 126 | **97** | |
>
> **The outline objective is fully met** and it needed a second fix to get there: `_with_score` skips
> `_score` entirely for a producer that pre-computes its own `score`, so `page_fraction` was absent for
> exactly those candidates and the multiplier silently became 1.0. A one-pixel-tall vector rule from the
> PDF footer was beating the plate because it is perfectly rectangular and carried no fraction.
>
> 🔴 **THE OBVIOUS MASK IS THE DANGEROUS ONE, AND IT NEARLY SHIPPED.** Erasing the OCR boxes looks right and
> scores beautifully — and on `596-BIN` it erased **the entire plate**:
>
> ```
> raw                    part_kept 100%   holes 1327   slots 124
> split only             part_kept  90%   holes 1090   slots  83
> split + ocr-selected   part_kept   0%   holes    1   slots   0   <- "best" numbers
> ```
>
> The third row only wins because there is nothing left to measure. Two compounding reasons: the ladder's
> regions are ink-snapped **cluster** boxes and one spans the drawing; and the size guard meant to protect
> the part assumed CAD ink — a printed outline is one large component, but a **hand-drawn** one is dozens of
> broken strokes, every one under any sane limit. That is precisely the sheet class this lane exists for.
> **A reader's rectangle may never widen the erase set.** Only what Fletcher–Kasturi calls text is erased.
>
> ◐ **The noise objective needs the cap, as the plan already said.** Masking removes 319 of 498 components;
> the surviving circles are fits to the letterhead and logo strokes, which the classifier calls *graphics*
> and which are not text. `feature_cap.py` (514 lines, S2 item 4) is the answer and is a port — explicitly
> outside P2's "no ports" scope.
>
> 🔍 **Five of eight mutants survived the first sweep** — the worst result of the three phases. `inked = page`,
> `inked_gray = gray`, `MAX_BOX_FRACTION = 1.0`, dropping `page_shape=`, and `OUT_OF_BAND = 0.0` all left
> every test green. The last is the sharpest: it turns the prior from a preference into a **gate**, and the
> test named *"the prior is a preference not a gate"* still passed, because `max()` returns a candidate even
> when every score is zero. All eight are red now.

> **P3 LANDED 2026-09-21 — the lane exists, and one claim is still unmeasured.**
>
> `geometry/spans.py` is ported by shape from `ink_dimensions.py` + the two weight helpers of
> `ink_faces.py`. **`spans` finally has a producer**, and the five consumers that were reading
> `page.get("spans") or ()` now get something.
>
> | | |
> |---|---|
> | producer on the corpus | **2–34 spans on 9 of 9 CAD drawings** |
> | the source's own measurement | *"the same logic on the full ink finds 31–47 candidate lines per sheet"* — I get **29** on `normaldrawing_1` |
> | handshake, in `page.measure` | a number on a measured span → **`px_per_mm`**, and holes gain `diameter_mm` |
> | no number on any span | `px_per_mm` stays `None` — a recorded absence, never a guess |
>
> **`scale._one_span` was the handshake all along** — `p0, p1 = span[0], span[1]`, then
> `px_per_mm = |p1 − p0| / the number nearest the midpoint`. It was written, tested and starved. The port
> conforms to that pair-of-points contract rather than inventing a richer one: the consumers were written
> first and four of them read the same shape.
>
> 🔶 **One deliberate departure from the source.** It used the weaker `_touches` on the thin pass and relied
> on LINE WEIGHT to have already removed the part — safe, because a thick edge is not in the thin mask.
> A hand-drawn fax has no weight hierarchy, so the part *is* in the thin mask, and at a corner one side
> touches the end of the other: measured here, **a plain 1-px rectangle produced four "dimension lines",
> its own edges.** Crossing is applied on both passes now. The source argues for it itself — *"this is what
> separates a dimension from a part edge when weight cannot"*.
>
> 🟡 **MEASURED ON REAL CAD PAGES (plane restored) — the lane resolves a scale, and the scale is WRONG.**
> `143-260302-5738-NGN-HX`, both pages, real cached OCR:
>
> ```
> page_01  ocr_rows=293  spans=32  px_per_mm 97.0     residual_pct 159.7  spans_agreeing 9
> page_02  ocr_rows=129  spans=27  px_per_mm 0.0371   residual_pct  58.7  spans_agreeing 2
> ```
>
> A 200 dpi page is 7.87 px/mm at 1:1, so 97 is ~12× too large and 0.0371 makes the part 22 metres wide.
> **`px_per_mm` is no longer `None` — that is P3 — and the cross-check correctly calls both readings
> garbage.** Disagreement as a recorded defect is exactly what §5.1 asked for, and it is already
> implemented in `scale._mean_spans`; it is now getting spans to disagree about.
>
> **The remaining fault is the BINDING, not the span.** `scale._one_span` picks the OCR region *nearest
> the span's midpoint*, and on a sheet with 293 OCR rows that is usually the wrong number. This is the
> precise failure `dimension_binding.py` (497 lines) was written to end — *"a draughtsman does not put the
> overall width anywhere: it sits in a band directly above or below the outline"* — and that port is S5 ①,
> deliberately **not** in P3. P3 built the lane; P5 aims it.
>
> ✅ **FIXED 2026-09-22 — see the MEASURE block below.**
>
> 🔴 **NEW, AND IT BLOCKED THE CORPUS: MEASURE ON A DENSE CAD PAGE DID NOT FINISH.** The same two-page
> drawing ran **42.7 minutes at >100 % CPU with zero reader connections** — READ had completed and both
> pages were cached — and was stopped without producing an IR. This is the quadratic-producer problem the
> memory records (*"a real page = ~3000 circles / ~4200 segments … fixtures use ~10, so quadratic
> producers pass tests and hang on the corpus"*), hit for the first time in this work. 596-BIN's single
> sparse page measures in ~110 s; a dense CAD sheet does not terminate in a usable time. **P1 made the
> READ replayable and MEASURE is now the wall.** Nothing below P5 can be measured on the standard tier
> until this is bounded — and it belongs with the cap (S2 item 4), which is what removes the entities
> those producers are quadratic in.
>
> ◐ **596-BIN produces 0 spans, and that is honest.** Its dimension lines are freehand: the morphological
> opening needs ~31 px of perfectly axis-aligned ink and a hand-drawn line wobbles out of the kernel. The
> stated recall limit already covered diagonal, angular and broken-line styles; **freehand wobble joins it**.
> That sheet needs the freehand lane (M10), which is why the gate drawing for P3 is a CAD sheet and not
> the one used for P0–P2.
>
> 🔍 Three of eight mutants survived the first sweep — the fallback was never exercised (the fixture's thin
> pass always succeeded) and nothing forced an exception. All eight red now.

> **MEASURE BOTTLENECK FIXED 2026-09-22 — 500.2 s → 65.5 s per page, and the job that ran 42.7 minutes
> and produced nothing now finishes in 177 s with a verified solid.**
>
> Profiled rather than guessed. `spatial`, the suspect the memory pointed at, was **2.0 s**.
>
> | producer | before | after | |
> |---|---|---|---|
> | annotations | **224.7 s** | **0.7 s** | 321× |
> | links | **115.7 s** | **1.6 s** | 72× |
> | arrows | 39.8 s | <0.5 s | |
> | split | 31.4 s | 11.8 s | |
> | **TOTAL** | **500.2 s** | **65.5 s** | **7.6×** |
>
> Four faults, all of the same family — *work already done, done again*:
>
> * `annotations._components` called `np.where(labels == index)` **twice per component**, each a full scan
>   of the 8.2-megapixel label image. A greyscale scan promoted to RGB makes every ink pixel "dark", so the
>   redaction producer alone raises thousands of components — ~82 billion comparisons for bounding boxes
>   `connectedComponentsWithStats` returns from the same pass that labels them.
> * `links._proximity` called `_dist` — three numpy allocations — on each of 300 × 3398 pairs. One (n, 2)
>   matrix and a vectorised argmin per region. *Swapping the sort for a `min` first barely moved it: the
>   cost was never the ordering.*
> * `links._geom_hit` scanned all 3398 entities for **every node** of a 4000-step BFS, per start, per
>   region. The index is now built once per traced page.
> * `arrows` and `split` each **recomputed the connected components** `page.measure` had already paid 18 s
>   for. Both now take them as an argument; the pool computes them exactly once.
>
> 🟢 **The end-to-end consequence.** `143-260302-5738-NGN-HX`, two pages, had run 42.7 minutes and written
> nothing. It now completes in **177 s** and emits the full shop tree — and for the first time in this work
> two Stage 8 checks that have said `skipped: no_solid` all along come back green:
>
> ```
> topology        ok: true   is_valid: true   152 faces, 450 edges
> step_roundtrip  ok: true   volume 72 552.78 mm³   delta 6.9e-09 mm³
> model.step 645 KB · model.stl 42 KB · flat.dxf 166 KB · cam_records 153 KB
> ```
>
> **The solid is built from uncapped noise** — 655 slots, 104 cutouts — so it is a verifiable solid of the
> wrong part, and `redimension` still skips for want of roles. The machinery is proven end to end; the
> answer still needs the cap (S2 item 4) and the roles (S5 ③).
>
> 🔍 **Two process notes.** A first bound of 20 s on the traced-walk guard distinguished nothing — it only
> went red while an unrelated mutant was slowing the same run; measured properly (indexed 1.42 s vs
> rebuilt-per-node 6.4 s) the bound is 3.5 s. And killing a hung sweep left `arrows.py` **mutated on
> disk** — the sweep's own anchor assertion caught it on the next run, which is the reason those
> assertions exist.

> **P4 + P5 LANDED 2026-09-22 — the reader may finally answer, and BIND is a stage.**
>
> 🔴 **THE SCHEMA FORBADE ITS OWN ANSWER.** `diameter_mm` sat in `FORBIDDEN` beside `bbox` and `center`,
> and every brief ended *"do not write millimetres"*. So the one lane that can read `9 × 30 × t2` off a
> sheet had no field to put it in, and `596-BIN` shipped an IR with one dimension and no sized feature
> while the model had already read all three. A READ VALUE AND A COORDINATE ARE NOT THE SAME RISK: a
> model's own bbox scored **IoU≈0** on this stack, so every coordinate-shaped key stays refused **in the
> schema** — `additionalProperties: false`, not a prompt rule — while a magnitude printed on the sheet
> arrives stamped `value_source: "read"` with the `linked_ocr` id it came from, and is RANKED against the
> ink rather than believed.
>
> 🔍 **AND THE BRIEF I FIXED WAS NOT THE BRIEF THE MODEL READS.** `semantic/skills` carries a 23-entry
> `BRIEFS` table and a `_render` that formats it — and `load()` reads the `.md` file, so `_render` has no
> production caller at all. The two had drifted: `dimensions.md` still said *"do not write millimetres"*
> after the table no longer did. **#24**, and it was caught only because a test asserted on the rendered
> text and the live text at once. The `.md` files are the artifact; all 23 now carry the value permission.
>
> 🔑 **THE PAYLOAD HAS IDENTITY.** `{"id": "h_004"}` × 417 is a list to guess from. Each citable row now
> carries its size and a normalised centre — and only the citable pools (`provenance.REFERENCEABLE` plus
> the outlines), because a feature pointing anywhere else is unresolvable by construction. **The asymmetry
> is deliberate:** a coarse centre goes IN so the reader can tell one circle from another; §7.3 still
> refuses to let a coordinate come back OUT. Being shown where something is is not being believed about it.
>
> 🟢 **BIND IS A STAGE, AND THE SPINE IS TEN.** `interpret → bind → represent`. Earlier it sees one lane;
> later the extent it would resolve is already what Stage 7 extruded. Four jobs, in `bind/resolve.py` and
> `bind/rank.py`:
>
> | | |
> |---|---|
> | ① scale | the binding's median, the printed 尺度, **and a read value over the pixels the ink measured** — the last is the only one that works on `596-BIN`, which produces zero spans |
> | ② millimetres | applied across holes · slots · cutouts · scallops, filling only what is absent |
> | ③ roles | `width`/`height`/`thickness` stamped on the rows bound to each axis — `represent._link_dims` has had `ROLE_PARAMS` all along and has never been handed a role by anything but the model |
> | ④ merge | §5.2, with every losing disagreement kept in `conflicts` |
>
> 🔑 **A TIE DOES NOT MOVE THE FIELD.** `vlm` sits LEVEL with `ink_span`, `sorted` is stable, and the
> caller lists the deterministic lane first — so a model reading `30` cannot displace a span measured at
> 29.8, and can only FILL an axis nothing else supplied. That ordering is the whole difference between S4
> being useful and a lane that scores IoU≈0 on positions deciding a dimension. A joined stamp
> (`ink_span+ocr_positioned`) ranks at its **worse** half; `extent_source` and `thickness_source` are kept
> apart, or a `t3.2` token would demote a measured width.
>
> 🔴 **#23 — THE BINDING RESOLVED A SCALE AND `page.measure` CONVERTED THE HOLES WITH THE OLD ONE**, from
> `scale_read`, computed twelve lines earlier. The better answer reached the record and nothing else. That
> is job ② and it is the reason it exists.
>
> 🟢 **`drop_unresolvable` → `mark_unresolved`.** 29 of 40 stored extractions cite an id they never
> declared, so deletion was the common path, not the rare one — and it destroyed two different things at
> once. A reader that read `t2.0` and then cited `plate.t` lost the READING along with the bad citation,
> and the record showed a sheet with no thickness rather than a thickness whose citation was wrong.
> **THE RECORD WIDENS AND THE SOLID DOES NOT:** `cad/features` skips `resolved: false` and `ir.driving`
> does too, because a feature with nothing to point at has no geometry to realise and a cut op with no
> position lands wherever `_centres` guesses. `builder.py`'s *link* features keep the delete. While
> looking for the guard that already did this, **#25**: `ir/features::realizable` is computed on every
> feature and read by no module in the tree.
>
> 🔍 **ONE MUTANT SURVIVED THE FIRST SWEEP, AND IT IS THE JOKE THIS DOCUMENT WRITES ITSELF.** The
> cross-check test called `bind.cross_check` directly, so neutering the stage's call to it left the test
> green — proving the function worked and **not that anything ran it**. A registered, tested, unreached
> operator, committed inside the test written to prevent one. It now asserts on what `resolve` returns.
>
> ⚖️ **One guard was moved rather than met.** `pipeline.py`'s 200-line cap was written for nine stages;
> ten costs about five more, so the number is 210 with the reason in the assertion, and a function-count
> check added beside it. Quietly deleting blank lines to clear a threshold is worse than moving it in
> public. Its real teeth — no crop, no branching — did not move.
>
> **GATES:** suite **923 passed · 1 skipped · 0 failed** (from 859), single process — two concurrent
> pytest runs produce a `MemoryError` that looks exactly like two failing CV tests, and cost a wrong
> attribution before the isolated run cleared them. **14 mutants proven red.**
>
> 🔴 **WHAT IS NOT MEASURED, AND THE CLAIM IS NOT BEING MADE.** There was no model plane this session, so
> **no drawing has been through this end to end.** The P4 gate — `9 × 30 × t2`, 2×φ4 + 1×φ5 in the IR —
> is UNMET, and so is P5's solid on the easy tier. What is proven is the machinery and its rules, on
> fixtures. **The attention widening (S4 item 5) is not built.** Per **L-018**, judge the corpus run that
> follows on GEOMETRY and text yield, never on a bare score.

**P0 and P1 are an hour each and everything else depends on them.**
**P2 is the cheapest large win in this document** — it writes no algorithm and ports nothing; it connects a
text mask that is already computed to the three producers currently blind to it, and consults a
`page_fraction` that is already on every candidate.
**P3 is the one that changes the result.**

**Target to beat:** **6 of 10 drawings read correctly against the sheet**
(`THE-READER-IS-AT-6-OF-10-2026-09-10.md`). Measure on a **10-drawing set** whose read cost is paid once
under P1 — **not** on 69, which is a multi-day background job and not an iteration loop.

### Out of scope for v2

* **Deleting or replacing the tree.** See §1.
* **Restoring `kernel/`, `vision/`, `eval/`, `benchmark/` as packages.** Named modules are ported *by shape*
  into the eleven stages. The deleted packages stay deleted.
* **Multi-part drawings** — `detect_parts_on_page`, `part_crops.py`, `combine_page_irs`. A real gap against
  the SKU reader and the bottom of its corpus scores; its own plan, once a single part builds.
* **Model-owned coordinates**, in any form, under any flag.

---

## 11. Source material

All recoverable at `a602e3b0`. **~4 200 lines to port by shape, against 111 928 deleted — that ratio is the
argument in §1.**

| lines | path | lands in |
|---|---|---|
| 219 | `vision/engineering_parser/ink_dimensions.py` | **S2 — the span producer** |
| 392 | `vision/engineering_parser/ink_faces.py` | S2 — thick/thin ink by JIS weight |
| 514 | `kernel/factory_kernel/feature_cap.py` | S2 — the cap |
| 263 | `vision/skills/cad_extraction.md` | **S4 — the reading checklist** |
| 483 | `vision/sketchir_grammar.py` | S4 — bounded-array constrained decoding |
| 122 | `kernel/factory_kernel/standing_notes.py` | S4 — sheet-wide notes a crop would lose |
| 497 | `kernel/factory_kernel/dimension_binding.py` | **S5 — band binding, `ocr_positioned`** |
| 342 | `kernel/factory_kernel/dimension_chain.py` | S5 — chain sums as cross-check |
| 116 | `kernel/factory_kernel/stock_gauge.py` | S5 — gauge from material callouts |
| 1011 | `kernel/factory_kernel/cad_j_repair.py` | **S9 — the operator ladder** |
| 257 | `kernel/factory_kernel/perimeter_holes.py` | S9 — chain-placed holes, count-guarded |

---

## 12. Appendix — reproductions

Every figure in §4 can be re-derived. Plane: `192.168.30.206` (Paddle `:8829`, UOCR `:9011`, Qwen `:8009`).

**The crash (M3)** — no plane needed:

```bash
cd projects/shinrai/factory/drawing_pipeline && ./.venv/Scripts/python.exe -c "
from drawing_pipeline.cad.standards import standards
for t in ['6904','0369043998','2026','30']:
    ir={'dimensions':[{'id':'d1','original_text':t,'value_mm':None,'geometry_refs':()}],'features':()}
    try: standards(ir); print('OK   ',t)
    except Exception as e: print('CRASH',t,type(e).__name__)"
```

**The two-largest-numbers rule (§3.3)** — no plane needed:

```bash
cd projects/shinrai/factory/drawing_pipeline && ./.venv/Scripts/python.exe -c "
from drawing_pipeline.evidence.wire import _sized
ocr=[{'id':f'o{i}','text':t} for i,t in enumerate(['306','50','143','16','t3.2'])]
print(_sized({'id':'outline_1','bbox':(100.,100.,1000.,250.)}, ocr))"
```

**The unreachable operators (§3.4)** — no plane needed:

```bash
cd projects/shinrai/factory/drawing_pipeline/drawing_pipeline
grep -rn "ResultCache\|run_job" --include=*.py . | grep -v runtime/   # -> nothing
grep -rn '"spans"' --include=*.py .                                    # -> readers only
grep -rn "split" --include=*.py . | grep -v "\.split("                 # -> stored, never read
```

**The ink lane (M6, M7)** — needs Paddle; ~130 s:
`scratchpad/probe_ink2.py <page.png> http://192.168.30.206:8829`

**The model read (M1, M2)** — needs `~/.shinrai/ai-ws.env` or `:8009`; ~6 s:
`scratchpad/probe_aiws2.py <page.png> 1500`

**Full suite:** `cd projects/shinrai/factory/drawing_pipeline && uv run pytest tests/ -q`
→ 602 passed · 1 failed · 1 skipped · ~98 s. Run it **twice**; the failure is order-dependent (M8).
