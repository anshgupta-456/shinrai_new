# DRAWING PIPELINE — Stage 9 DELIVER

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-19** · Branch: `feat/linear8-pipeline`
Spec of record: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §4.7–4.9 · §11.0a · §11.7 · build-order 10d · 19
Ledger: [`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md)

This is the Stage 9 **working document**. The shop's primary deliverable is **not** a STEP file. It is `cam_records.json` in the CAM dialog palette: `{primitive, XL, YL, dia, angle, count, pitch, offsetX, offsetY}`. Spec §11.0a: that record is reachable from stages **1–6 only**. Stage 7 GCS / OCCT / unfold are the long path. A failure on the long path degrades to unvalidated records, not to nothing.

`pipeline.deliver` calls `cad.deliver` and **spreads** the dict onto the job, so `cam_records` sits at the job root rather than inside `job["cad"]`.

Dual 69 stays stopped. `:8009` is not killed. CadQuery / build123d / ezdxf are installed. A kept solid writes AP242 `model.step`. No solid is still `()`. `flat.dxf` is a real ezdxf document. Per-part files, nest `document.step`, derived `drawing.svg` / `drawing.pdf`, `model.stl`, and `preview.png` are wired. `formed.step` is the same body until Stage 7 forms a bend.

---

## Why this stage exists

The customer programmes a punching machine from a dialog, not from BRep. Test 19 is the ground-truth pair: a 306×50 rectangle, three Ø10.3 holes (M12 tap drill) at pitch 143, three 17×12 obrounds at 90°. If those numbers are wrong, STEP being pretty does not matter.

A thread is a cylindrical hole at tap-drill diameter plus annotation, never a helix. `3-M12` therefore emits `dia=10.3`, not 12.

BOM and PMI ride along so quoting does not re-parse the drawing. A blob that cannot be written is `()`, never a zero-byte file.

---

## What this stage receives

| Input | Source | Why it is here |
|---|---|---|
| Stage 6 IR | `job["ir"]` | features + dimension callouts; enough for 10d and the derived drawing |
| Stage 4 package | `job["package"]` | material / thickness for BOM; §4.4a parts |
| Stage 7 `job["cad"]` | optional | sheetmetal harvest / PMI standards / solids for STEP / STL / nest |
| `out_dir` | optional | persist the artifact tree; absent means in-memory only |

10d `cad.cam` does **not** require `cad.build`. A job that stopped after Stage 6 still emits records, a derived drawing, and a preview. STEP / STL stay `()` until a solid exists.

---

## What this stage does / does not

**Does:** emit CAM records from IR feature types (`outline`→rectangle, `hole`/`hole_pattern`/`thread`→circle, `slot`→obround) · resolve thread callouts through `cad.standards` tap-drill tables · write BOM material / thickness / blank length / bend count / cut length · attach PMI from resolved standards · attach DFM findings · write `flat.dxf` (OUTLINE / CUT / BEND) · write AP242 `model.step` / `formed.step` when a solid exists · copy `pmi.json` / `bom.json` / `parts.json` from the same rows · emit per-part `parts/<id>/model.step` and `flat.dxf` · nest `document.step` (side by side, no mates) · regenerate `drawing.svg` / `drawing.pdf` from the IR · write `model.stl` / `preview.png` · persist the tree when `out_dir` is set.

**Does not:** OCR · fit a circle · bind `φ12` in Stage 3 · ask Qwen · crop · run GCS · write `verified` · invent a millimetre the IR did not already carry · form a bend (Stage 7; `formed.step` stays the flat body until `cad["formed"]` exists) · duplicate a plate `quantity` times in the nest.

---

## Data contract

`pipeline.deliver` spreads:

```
{ cam_records: ({primitive, XL?, YL?, dia?, angle, count?, pitch?, offsetX?, offsetY?}, ...),
  bom: {material, thickness_mm, blank_length_mm, bend_count, cut_length_mm},
  parts: §4.4a rows with union_evidence,
  document_bom: one row per part with quantity,
  pmi: standards rows,
  dfm: Stage 8 findings blob,
  artifacts: {cam_records.json, model.step, formed.step, flat.dxf, pmi.json, bom.json, parts.json,
              document.bom.json, document.step, drawing.svg, drawing.pdf, document.drawing.pdf,
              model.stl, preview.png, parts: {<part_id>: {model.step, formed.step, flat.dxf, ...}}} }
```

Test 19 ground truth:

| primitive | fields |
|---|---|
| rectangle | XL=306 YL=50 |
| circle | dia=10.3 count=3 pitch=143 offsetX=10 offsetY=-10 |
| obround | XL=17 YL=12 angle=90 count=3 pitch=143 offsetX=10 offsetY=11 |

A hole with no thread callout keeps its measured diameter. Unknown `feature_type` contributes nothing.

`model.step` without a job directory is in-memory AP242 text (`ok`, `schema: AP242`, `step` starting `ISO-10303-21;`). A path still writes a file. No solid is `()`, never a zero-byte file.

Four identical plates are one BOM row at qty 4 and **one** nest instance.

---

## Named functions

```
cad.cam        ← ir → cam_records   (10d; no solver)
cad.flat_dxf   ← ir + sheetmetal → ezdxf doc
cad.model_step ← cad.solids → AP242 ({ok, schema, step} or ())
cad.drawing    ← ir → {svg, pdf}     (outline + holes + stated dimensions)
cad.preview    ← ir → {png}
cad.model_stl  ← cad.solids → {stl} or ()
cad.nest_step  ← per-part solids → AP242 nest (gap 10 mm, no assembly)
cad.deliver    ← job → cam_records + bom + pmi + dfm + artifacts
pipeline.deliver ← funnel slot; spreads cad.deliver onto the job
```

`cad.crop` is still `KeyError`.

---

## What Stage 9 does not do

| Later / elsewhere | Why it is not this stage |
|---|---|
| Golden derived-drawing vs source sheet | corpus gate, not a unit gate |
| Forming a bend into `formed.step` | Stage 7; needs a bend line. Slot looks at `cad["formed"]` when present |
| Dual 69 / sidecar `FACTORY_PIPELINE_MODE` | measurement / deploy |
| Killing `:8009` | not required |
| FreeCAD / SolveSpace | legal / GPL |

---

## In-stage leftover (closed 2026-09-19)

OCCT and ezdxf are installed. The leftover after STEP/PMI wiring was the rest of §11.7: per-part files, the nest, the derived drawing, and the cockpit mesh.

1. **Per-part tree** — `artifacts["parts"][<part_id>]` holds `model.step`, `formed.step`, `flat.dxf`, `model.stl`, `drawing.svg` / `.pdf`, `preview.png`, `cam_records.json`, `bom.json`. Quantity does not clone files.
2. **`document.step`** — `cad.nest_step` places each part's solid side by side with a 10 mm gap. No mates.
3. **`drawing.svg` / `drawing.pdf` / `document.drawing.pdf`** — regenerated from the IR outline, holes, and stated dimensions. No solid required.
4. **`model.stl` / `preview.png`** — STL from the kept B-rep (CadQuery export); PNG from the same 2D marks as the drawing.
5. **`document.bom.json` / `cam_records.json`** — the same rows already on the job, named as files.
6. **`out_dir`** — persist the tree (`parts/<id>/model.step`, …). A missing blob is skipped, never a zero-byte file.

`formed.step` remains the flat body until Stage 7 writes `cad["formed"]`. Punch forming is Stage 7.

---

## Gates

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_cad_cam.py tests/test_cad_deliver.py tests/test_cad_dxf.py tests/test_cad_step.py tests/test_cad_drawing.py tests/test_cad_stl.py tests/test_cad_nest.py tests/test_pipeline.py tests/ -q
```

Must stay green: Test 19 field-for-field; cam without a solved sketch; deliver M12→10.3; BOM material/thickness/cut_length; `flat.dxf` has OUTLINE/CUT/BEND; a 10×20×3.2 solid writes AP242 and STL; no solid → `model.step` / `formed.step` / `document.step` / `model.stl` are `()`; drawing/preview come from the IR; two parts nest without assembling; `out_dir` writes `parts/<id>/model.step`; `pmi.json` is the resolved rows; `pipeline.py` <200 lines; `pipeline.crop` KeyError.

Current gates (2026-09-19 leftover): full suite **570 passed**, 1 skipped.
