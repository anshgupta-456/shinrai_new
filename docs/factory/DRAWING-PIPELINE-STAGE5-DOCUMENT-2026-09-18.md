# DRAWING PIPELINE — Stage 5 INTERPRET

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-18** · Branch: `feat/linear8-pipeline`
Spec of record: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §4.5 · §6 · §7.3 · §9.1 Tests 2, 4, 6, 7, 14, 15
Ledger: [`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md)
Plan: [`../superpowers/plans/2026-09-18-stage5-interpret.md`](../superpowers/plans/2026-09-18-stage5-interpret.md)

This is the Stage 5 **working document**. LINEAR-8 has no INTERPRET stage — Qwen lived inside the old Factory CAD tree as SketchIR with coordinates. That coordinate authority is **not** this stage. Here Stage 5 is **INTERPRET**: Qwen + skills, answers in **references**, never coordinates. The former SKU's `cad_extraction` engineering checklist is reused as vocabulary and reading discipline only; it does not restore model-emitted geometry or a second CAD path.

Stages 1–4 are already on the funnel (`pipeline.run`). Stage 3 owns every number as a fit residual. Stage 4 owns the document-level package and the Test 1 bind (`diameter_mm = 12` from a drawn link). Stage 5 does not re-fit, does not re-OCR, and does not write a bbox. Dual 69 stays stopped. `:8009` is not killed. SAM/M-LSD/ESRGAN files are not downloaded. `cad/cam.py` is 10d, after Stage 6.

`pipeline.interpret` is wired to `semantic.interpret`. Without an injected `ask` and with an empty plugin URL, `features=()`. The vision look is a **plugin table**: `qwen` is the default row, not the only model.

---

## Why this stage exists

Stages 1–4 know **where** ink is and **what glyphs** the sheet carries. They do not know that `4-φ12` is one pattern of four holes, that `面取り` is a chamfer, that `(46)` is reference, or that `勝手違い` mirrors the part. Those are engineering meanings.

The old Factory CAD asked Qwen to **draw** the part. Prompt rule 5 (`model it or drop the dimension`) did not close dangling targets — `ha1` was copied out of the example; `plate.t` and bare `h1` still shipped. A prompt cannot own coordinates. **Enforcement is structural (§7.3):** the response schema has **no coordinate field**. Qwen names ids that Stage 4 already minted. An unresolvable id drops at the boundary. Coordinates are then read from the evidence, never from the answer.

## 2026-09-19 — why the easy NAM plate regressed

The former SKU's working behavior was not carried across the rebuild. Its
Qwen3.5-9B lane loaded `vision/skills/cad_extraction.md`, looked at the complete
page and returned complete SketchIR. The new branch removed that tree in
`97c28535`, then proved `ja_plate_t10` with **injected OCR** and CPU INTERPRET.
That proof established CAD emission from known labels; it did not establish
live drawing understanding.

The live NAM run then had three independent losses:

1. `FACTORY_INTERPRET_URL` was empty and the local sidecar was launched with
   `FACTORY_INTERPRET_PLUGIN=cpu`, so no model looked at the page.
2. Paddle and Unlimited-OCR URLs were absent on the first run.
3. After Paddle was connected, `LiveReaders` still passed a page `dict` to the
   shared linear8 parser that expects `page.page_number`. Each successful HTTP
   answer was discarded after parsing, while the fail-soft ladder continued.

The third defect explains the misleading runtime shape: a simple four-page PDF
could remain `extracting` for many minutes while 24 treatments were posted and
still finish with no OCR dimensions.

### Compatibility contract

The repair is additive and bounded:

- adapt the Stage 1 page dictionary to the shared OCR parser contract;
- feed live Paddle JA / Paddle Latin / UOCR rows into Stage 4;
- load a current-pipeline `sku_cad_extraction` skill distilled from the old SKU
  checklist;
- let Qwen identify page kind, part family, feature meaning and the OCR ids for
  width / height / thickness;
- keep the response coordinate-free and resolve every answer against Stage 4;
- retain CPU INTERPRET as fail-soft fallback;
- retain the current Stage 6–9 IR, CAD, verification and artifact path as the
  sole authority.

`パターン作図` pages are `cam_screenshot`, but they still complete READ,
MEASURE and INTERPRET. Their evidence remains inspectable. Page role excludes
them only when Stage 4 assigns manufacturing parts and when CAD aggregates
part evidence; it never skips a pipeline stage.

---

## What Qwen receives

One look per page (the size-of-the-question rule that `page_extents` proved). The payload is the Stage 4 page block plus the page image — not a crop of a part, not the whole bundle concatenated.

| Input | Source | Why it is here |
|---|---|---|
| page PNG | Stage 1 `image_path` | the picture; Qwen looks, it does not measure |
| consensus OCR | Stage 4 `pages[].ocr` | `id`, `original_text`, `normalized_text`, `language`, `bbox` already settled |
| geometry pool | Stage 4 `pages[].geometry` | outline / holes / slots / views / freehand / annotations as **ids** |
| drawn holes | Stage 4 `pages[].holes` | `id`, `diameter_mm` when Stage 4 bound it, else pixel geometry only |
| scale | Stage 4 `pages[].scale` | `px_per_mm` or its absence — Qwen must not invent millimetres |
| spatial | Stage 4 `pages[].spatial` | typed id pairs (`same_radius`, `rectangular_arrangement`, `concentric`). Pairwise `near` / `inside` stay in the package for CAD and are not sent to the model |
| links | Stage 4 `pages[].links` | `annotates` via `leader_line` / `dimension_span` |
| page notes | Stage 4 `pages[].page_notes` | sheet-scoped `穴は13φ`, `t3.2`, 材質 — they reach every part on the page |
| parts on this page | Stage 4 `parts` filtered by `page_id` | labelling only; Qwen does not split or crop |
| skills | `semantic/skills/*.md` | the vocabulary of this look |

Qwen does **not** receive: engine disagreement rows, producer residuals, raw paddle/uocr, a part crop, a coordinate it is asked to fill in.

---

## What Qwen does / does not

**Does:** interpret evidence · name engineering features · associate text with geometry by **id** · read Japanese notes · read dimensions, tolerances, threads · propose relationships as id pairs · flag handwriting / strike-through / highlighter as labels on existing ids.

**Does not:** OCR · invent a dimension · detect a circle · write `bbox` / `center` / `points` / `x` / `y` · bind `φ12` (Stage 4 already did, or refused) · crop a part · call `:8009` from a test unless the test injects a reader.

---

## Data contract

`pipeline.interpret` writes `job["features"]`. Absence is `()`. Each feature:

```
{ feature_type, count?, geometry_refs, linked_ocr, confidence, page_id }
```

Spec example:

```json
{ "features": [ { "feature_type": "hole_pattern", "count": 4,
                  "geometry_refs": ["ink_hole_001","ink_hole_002","ink_hole_003","ink_hole_004"],
                  "linked_ocr": ["ocr_001"], "confidence": 0.9 } ] }
```

| Field | Rule |
|---|---|
| `feature_type` | open string. Outside the skill set is still a feature (Test 6). Never discarded here |
| `geometry_refs` | ids that exist on the Stage 4 package. Empty → drop unless `linked_ocr` exists |
| `linked_ocr` | ids that exist on `pages[].ocr`. Empty → drop unless `geometry_refs` exists |
| `count` | from the callout (`4-φ12` → 4). It does **not** mean four holes were found |
| `confidence` | the model's, recorded, never a skip-score |
| `page_id` | stamped by this stage, not by Qwen |

A feature with **neither** `geometry_refs` nor `linked_ocr` cannot exist (§7.1). `provenance.drop_unresolvable` is the boundary. Coordinates for a surviving feature are read later from the evidence ids — Stage 6 / BUILD, not here.

**Schema forbids coordinate-shaped names.** Mutation-proven: add `bbox`, `center`, `points`, `x`, `y`, `cx`, `cy`, `width_px`, `height_px`, `radius_px` to the response schema and the test goes red. Diameter millimetres already live on Stage 4 holes; Qwen must not write `diameter_mm`.

---

## Callable

```python
from drawing_pipeline.semantic import call

features = call(
    "semantic.interpret",
    package,                    # Stage 4 evidence.document result
    images=page_images,         # page_id -> PNG path or array
    ask=injected_ask,           # tests inject; live path is the named plugin
    plugin="qwen",              # optional; default row, or FACTORY_INTERPRET_PLUGIN
)
```

`semantic.interpret` is: load the skill bundle → ask once per page → drop unresolvable refs → stamp `page_id`. A typo in the name is `KeyError`.

Live transport (`semantic.ask`) looks up `PLUGINS[name]` then posts temperature **0**, fixed seed, the reference-only JSON schema. An undeployed URL falls back to `PLUGINS["cpu"]`: `features` from Stage 4 ids, recorded, the document continues. Tests never need `:8009`.

`pipeline.interpret`:

```python
def interpret(job):
    from drawing_pipeline.semantic import call as semantic_call
    return {**job, "features": semantic_call("semantic.interpret", job.get("package") or {}, ask=job.get("ask"), plugin=job.get("plugin"))}
```

Lazy import. `drawing_pipeline/__init__.py` and `ocr/` must not import `semantic/openai_compat.py` (0c: that module talks HTTP).

---

## Plugin table — swap the model without editing interpret

The look is a named row, not a Qwen-only module. `qwen` is the default. Adding or changing a model is `plugins.register` plus env, never a new `if model ==`.

```python
from drawing_pipeline.semantic import PLUGINS, call

call("plugins.register", "other", {
    "ask": "drawing_pipeline.semantic.openai_compat:ask",  # or a callable
    "model": "the-weights-id",
    "url_env": "FACTORY_INTERPRET_URL",
    "model_env": "FACTORY_INTERPRET_MODEL",
})
```

| Knob | What it does |
|---|---|
| `PLUGINS["qwen"]` | default row: openai-compat ask, `qwen35-9b-vision`, URL/model env keys, **`fallback: cpu`** |
| `PLUGINS["cpu"]` | named skill functions over Stage 4 ids. No CUDA. No POST. |
| `plugins.register(name, spec)` | add or replace a row. Unknown name at ask time is `KeyError` |
| `FACTORY_INTERPRET_PLUGIN` | which row to use (`qwen` if unset; qwen with empty URL runs cpu) |
| `FACTORY_INTERPRET_URL` | OpenAI-compatible POST URL. Empty → cpu fallback, never `:8009` |
| `FACTORY_INTERPRET_MODEL` | overrides the row's default model id |
| `job["plugin"]` / `job["ask"]` | funnel forwards both; tests inject `ask` |

`openai_compat` is the shared transport, not a second stage. Compact payload is ids + text only — no bbox for the model to fill.

The old `vision/extract_sketch_qwen9b.py` SketchIR schema (entities with `points`, dimensions targeting `h1`) is **not** this stage and is **not in this checkout**. Do not wait for it. Do not reintroduce its coordinate fields.

The old `vision/extract_sketch_qwen9b.py` SketchIR schema (entities with `points`, dimensions targeting `h1`) is **not** this stage and is **not in this checkout**. Do not wait for it. Do not reintroduce its coordinate fields.

---

## Skills (§6)

`vision/skill.py` / `FACTORY_SKILLS_DIR` / `cad_extraction.md` are **not** in this checkout. Stage 5 skills live under `drawing_pipeline/semantic/skills/`. Four Factory skills the spec named (`cad_extraction`, `cad_reverify`, `doc_genius_markdown`, `engineering_understanding`) are the **old** look; `cad_extraction.md` taught `ha1` and is not loaded here.

Cut: `gd_t` · `surface_finish` — zero occurrences in 151 drawings (§9.0.3 R7).

Every skill file states this rule:

> `4-φ12` means four instances of diameter 12. It does **not** mean four holes exist.
> Find the corresponding geometry evidence. Where correspondence cannot be established, say so and preserve
> the uncertainty. Never invent geometry the evidence does not contain.

| Skill | Job | Gate |
|---|---|---|
| `dimensions` | which OCR row is a driving dimension | Test 1 already bound; this names the feature, does not re-bind |
| `holes` | a linked circle is a hole, not a boss, not a radius callout | Test 1 ids |
| `hole_patterns` | `4-φ12` + four `same_radius` / `rectangular_arrangement` members → **one** `hole_pattern` | **Test 2** |
| `slots` | `長穴` / obround | linked slot ids |
| `chamfers` | `面取り` · `2-C5` · `C40` | **Test 4** |
| `fillets` | `R` on a corner, not a hole | must not steal a hole's `R` |
| `counterbores` / `countersinks` | 座ぐり / 皿 | ids only |
| `threads` | `M8` · `2-M6 深10` | designation on the hole id; not a helix |
| `tolerances` | `φ12H7` rare; ISO 2768 when none stated is Stage 7 tables | do not invent a band |
| `views` | `第三角法` / `A矢視` as view **ids** | no new bbox |
| `relationships` | concentric · tangent · parallel · symmetric as id pairs | spatial evidence is the seed; Qwen proposes, Stage 6 stores |
| `manufacturing` | `レーザー` · `曲げ` as notes on the part id | not geometry |
| `japanese_engineering` | JIS vocabulary; `original_text` never pre-translated | **Test 4** |
| `welding` | `溶接` · `裏側M5N溶接` · weld-stud holes | corpus-demanded |
| `handedness` | `勝手違い` — mirrors, does not invent a second outline | Stage 4 already set `handed`; this confirms |
| `ordinate` | baseline from one datum; do not sum a chain | 25 drawings |
| `flat_pattern` | `展開` is a view of the blank, not a second part | 38 drawings |
| `parametric_template` | outline is **not** the part; table is. No diameter bind | Stage 4 already unbound; this must not re-bind |
| `reference_dimensions` | `(46)` is REFERENCE, never driving | **Test 15** |
| `handwriting` | struck printed value is not driving; handwritten value is a **correction** | **Test 14** |
| `title_block` | 番号 · 部品名称 · 材質 · 数量 · 図番 · 尺度 | Stage 4 already read quantity; this must not override a boxed `×4` with a guess |

Load is a named table (`skills.load` / `skills.bundle`). An unknown skill name is `KeyError`. A missing file is an empty contribution, not a skipped look.

---

## Tests this stage owns

| # | Input | Must produce |
|---|---|---|
| **2** | 4 circles + `4-φ12` | four geometry entities already in the package · **one** `hole_pattern` · count 4 · `geometry_refs` = those four ids · Ø12 stays on the Stage 4 holes, not invented here |
| **4** | `面取り` | `original_text` intact · a chamfer feature via `japanese_engineering` · no pre-translation |
| **6** | `feature_type` the skill set does not name | the feature **survives** as data, `status` left for Stage 6 (`proposed`). Never dropped because the enum is unknown |
| **7** | misleading picture, correct Stage 4 geometry | surviving features' positions come from evidence ids. Schema has no coordinate field. Mutant: add `bbox` to the schema → red |
| **14** | struck printed value + handwritten replacement | struck id is not driving; handwritten reaches the operator **as a correction** |
| **15** | `(46)` beside driving `143` | `(46)` tagged reference; must not become a driving dimension feature |

Tests 1, 5, 8–11 stay Stage 4. Tests 3, 12, 13, 16 stay READ/MEASURE. Tests 17–18 real PDFs stay a corpus gate. Test 19 is 10d (`cad/cam.py`) and needs Stage 6 ids, not this stage's coordinates.

Each of 2 / 4 / 6 / 7 ships with a proven mutant: remove the guard and the test goes red.

---

## Named functions

```
semantic.interpret     ← package + images → features[]
semantic.ask           ← one page look (plugin table; injected in tests)
semantic.schema        ← the response schema; no coordinate-shaped names
semantic.plugins       ← tuple of plugin names; qwen is the default
plugins.register       ← add/replace a model row
skills.load            ← one skill file by name
skills.bundle          ← the table of skills this look carries
provenance.drop_unresolvable  ← reuse Stage 4; unresolvable geometry_refs / linked_ocr drop
pipeline.interpret     ← the funnel slot; calls semantic.interpret
```

---

## What Stage 5 does not do

| Later / elsewhere | Why it is not this stage |
|---|---|
| Stage 4 bind of `φ12` | already done; repeating it lets Qwen invent 12 |
| Stage 6 `ir/relationships.py` + `parse_document` | references become `SemanticFeature` / `Relationship` there |
| Stage 7–9 BUILD / VERIFY / DELIVER | solver, OCCT, CAM records |
| Dual 69 | measurement, not a code gate |
| Downloading SAM / M-LSD / ESRGAN | operator deploys files; Stage 3 decode stays `()` |
| Killing or loading `:8009` in unit tests | inject `ask`; live URL is fail-soft absence |
| `cad_extraction.md` / SketchIR entities | old look; taught `ha1`; coordinate fields |
| Cropping a part for Qwen | a part is ids; the page image is the page |

---

## Wiring already in place

| Piece | State |
|---|---|
| `pipeline.STAGES` includes `"interpret"` | ✅ runs every job |
| `pipeline.interpret` | ✅ `semantic.interpret`; injected `ask` fills `features`; empty URL → cpu plugin |
| Stage 4 package (ocr ids, holes, spatial.members, links, page_notes) | ✅ unit-closed |
| `provenance.drop_unresolvable` | ✅ |
| `ir/engineering_ir.parse_document` | ✅ Stage 6 stub; unknown `status` does not null the IR |
| `semantic/` named table + coordinate-free schema | ✅ |
| Plugin table (`PLUGINS["qwen"]` + `openai_compat`) | ✅ swap via `plugins.register` / env; page PNG + skill markdown + compact evidence (ids, scale, parts); HTTP error recorded on `interpret_errors` |
| `semantic/skills/*.md` (22 names; no `gd_t` / `surface_finish`) | ✅ bodies loaded into the look, not names only |
| `PLUGINS["cpu"]` | ✅ named skill functions; Tests 2/4/14/15 on CPU; no CUDA |
| `FACTORY_INTERPRET_URL` / `MODEL` / `PLUGIN` | ✅ env example + compose; **empty URL default** so `:8009` is not taken; empty/HTTP → cpu |
| Live measured look on `:8009` | ❌ plane unreachable from this laptop 2026-09-18. Not required: cpu look is the connected path. GPU POST remains opt-in (`FACTORY_INTERPRET_LIVE=1`) |
| `FACTORY_PIPELINE_MODE=drawing_pipeline` sidecar | ❌ `factory_pipeline.py` not in this checkout |

---

## Gates (when build starts)

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_semantic_*.py tests/test_pipeline.py -q
uv run pytest tests/ -q
```

Must stay green: schema AST / keys have no coordinate-shaped names; Test 2 one pattern not four extra holes; Test 4 `面取り` verbatim; Test 6 unknown type kept; Test 7 positions from evidence; injected `ask` never needs `:8009`; undeployed URL → cpu features; unknown plugin `KeyError`; `pipeline.crop` still `KeyError`; 0c still free of `openai_compat` imports.

Full suite **343 passed**, 1 skipped / 18.61 s (2026-09-18). `pipeline.py` **198 lines**. Empty GPU URL runs the cpu plugin. Live `:8009` stays opt-in and was not taken. Stage 6 relationships are not this stage.

---

## Build order (this stage only)

1. ✅ Named `semantic.FUNCTIONS` + `call` + schema with no coordinate field (Test 7 mutant).
2. ✅ `semantic.interpret` over an injected `ask` — no HTTP.
3. ✅ `drop_unresolvable` on `geometry_refs` / `linked_ocr`.
4. ✅ Skill files + bundle table. Test 2 (`hole_patterns`) and Test 4 (`chamfers` + `japanese_engineering`) against injected answers that cite Stage 4 ids.
5. ✅ Tests 6, 14, 15 on injected answers.
6. ✅ Wire `pipeline.interpret` to `semantic.interpret`. Injected `ask` fills `features`; later stages stay empty.
7. ✅ Plugin table + fail-soft `openai_compat`. Fake POST unit-gated. Empty URL / HTTP error → `PLUGINS["cpu"]`. Live `:8009` is opt-in and not required. Dual 69 not run.

Qwen is still not a coordinate. Next build is Stage 6 REPRESENT — [`DRAWING-PIPELINE-STAGE6-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE6-DOCUMENT-2026-09-18.md).
