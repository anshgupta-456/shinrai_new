# Factory CAD — the full drawing-to-3D pipeline, explained

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-24** · Describes the **live** pipeline (`FACTORY_PIPELINE_MODE=pipeline_a`), sourced from
`projects/shinrai/factory/` (`api/main.py`, `vision/factory_pipeline.py`, `vision/pipeline_a.py`,
`kernel/factory_kernel/*`).

## How to read this document

| If you want… | Read |
|---|---|
| The idea in two minutes | §1 Big picture → §3 Brief flowchart |
| Every step, every branch | §4 Full flowchart → §5 Step by step |
| The data that flows between steps | §6 Data model |
| One topic end-to-end | §7 Holes · §8 Multi-part documents · §9 Operator loop |
| To debug or operate it | §10 API · §11 Files on disk · §12 Tracing · §13 Settings |
| What is still wrong | §14 Known issues and measuring lessons |

Companion documents: the incident-level reference
[`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md) (same step numbers), the file map
[`FACTORY-CAD-WORKING-TREE.md`](FACTORY-CAD-WORKING-TREE.md), and the proposed replacement
[`LINEAR-8-PIPELINE-2026-09-16.md`](LINEAR-8-PIPELINE-2026-09-16.md) (design only, §15).

---

# 1. Big picture

## What goes in, what comes out

**In:** a 2D engineering drawing a customer sent — a vector PDF, a scanned fax, a phone photo, a hand
sketch on an order form (注文書). Often Japanese, often several pages, sometimes several parts on one page.

**Out**, for each job:

| Output | File | What it is for |
|---|---|---|
| 3D mesh | `model.stl` | What the operator orbits on screen (OpenSCAD) |
| Manufacturing solid | `model.step` | B-Rep for CAM / the shop (CadQuery on OCCT, AP242) |
| Flat pattern | `profile.dxf` | Laser / punch profile, holes layer, bend allowance |
| The model as data | `ir.json` | **SketchIR** — the one description all three files are generated from |
| Spec + tolerance | on the job record | JA/EN spec text and tolerance table |
| An honest claim | `readiness` | `draft` → `review_required` → `quote_ready` |

## The rules everything follows

1. **Trust law.** *OCR owns the printed numbers. Ink (OpenCV) owns where things sit on the page. Models may
   propose what the part **is**. The deterministic kernel decides.* A vision model's own bounding boxes
   scored IoU≈0 against known positions on this stack, so models never own coordinates.
2. **Always emit.** If there is any buildable geometry, produce a 3D model and flag what is wrong, rather
   than refusing. The operator has to *see* a wrong hole to fix it. (`FACTORY_ALWAYS_EMIT`, default on.)
3. **Honesty lives in `readiness`, not in withholding.** A model emitted with open questions is
   `review_required`. Only a clean model with all four files is `quote_ready`.
4. **Fail closed.** An unknown clarify code is treated as a hard blocker. An unsupported CAD op fails the
   emit rather than silently dropping a hole. Tenant mismatches are 404.
5. **Missing evidence becomes a question, not a guess.** No scale → no holes in mm. A count with no
   positions → a note to the operator, not a row of invented holes.

## Vocabulary

| Term | Meaning |
|---|---|
| **SketchIR** | The JSON model of the part: 2D entities (outline), dimensions, features (holes, cutouts, slots), ops (extrude / revolve / bend / loft / tray), clarify questions, metadata. §6. |
| **Pipeline A** | The deterministic reader: classify → engineering parser → ink lane → constraint graph → SketchIR. Produces a *candidate*. |
| **VLM** | The vision-language model, **Qwen3.5-9B** on `:8009`. Reads every drawing and proposes topology. |
| **Ink lane** | OpenCV on the page image: outline, scale (px per mm), drawn holes. |
| **Callout** | Printed feature text: `4-φ9`, `2-6.6キリ`, `長穴 10×20`, `t3.2`, `P.C.D 80`. |
| **Doc lane / PixelRAG** | Qwen reads a page into markdown when OCR is too thin. Text only, never geometry. |
| **CAD-J repair** | Deterministic repair operators run against verify complaints, kept only if they verify better. |
| **Clarify** | A question for the operator, bilingual (`message_en` / `message_ja`), soft or hard. |
| **Standing note** | A clarify that must survive a clean run (e.g. "holes placed from the description"). |
| **Evidence rank** | Which source wins a conflict: operator 6 › OCR callout = VLM = ink span 5 › OCR-positioned = CV 4 › constraint graph 3 › unstamped 2 › guess 1. |
| **Child / join** | For multi-part documents: each part runs as a child pipeline; the results are joined into one document. |
| **Readiness** | Server-computed quote claim, separate from lifecycle status. |

---

# 2. Architecture — services, models, code

## Services and models

```mermaid
flowchart LR
  FE["Browser<br/>/factory/sketch"] -->|JWT + x-shinrai-product: factory| CORE["Core BE :3001<br/>auth · tenant binding"]
  CORE -->|X-Shinrai-Tenant| API["Factory API :8420<br/>job worker + kernel"]
  API --> ING["Ingest :8209<br/>PaddleOCR-jpn · render"]
  API --> QWEN["Qwen3.5-9B :8009<br/>triage · doc lane · extract"]
  API --> E4B["E4B / Qwopus :8004<br/>conductor plan"]
  API --> G26["Gemma 4 26B :8003<br/>QA (looks only)"]
  API --> SCAD["OpenSCAD :8421<br/>STL + PNG"]
  API --> CQ["CadQuery :8422<br/>STEP"]
```

| Port | Service | Used in steps | Owns |
|---|---|---|---|
| `:3001` | Core BE (`BE/src/routes/factory.ts`) | 2, 18 | Auth, product check, tenant binding, proxy |
| `:8420` | Factory API + kernel (`api/main.py`) | 3–18 | The job, every deterministic decision |
| `:8209` | Ingest: PaddleOCR-jpn (`det_limit_side_len=2880`), PDF render | 4, 5 | Printed text + boxes, page images |
| `:8009` | Qwen3.5-9B vision | 6a, 8, 13 | Page kind, markdown, topology proposal |
| `:8004` | E4B / Qwopus conductor | 7 | Extraction plan (text in, JSON out) |
| `:8003` | Gemma 4 26B "genius" | 15 (13 retry) | QA mismatch list — never edits |
| — | OpenCV (in process) | 5, 10, 12 | Circles, outline, scale, hole positions |
| `:8421` | OpenSCAD render sidecar | 17 | `model.stl`, `preview.png` |
| `:8422` | CadQuery compile sidecar | 17 | `model.step`, bounds, volume |

All of it is on-prem. The model plane is **single-slot**: one job at a time; a parallel job can take it
down.

## Code map

| Folder / file | Role |
|---|---|
| `api/main.py` | FastAPI app: job CRUD, `_run_upload_pipeline` worker, finalize (`_finalize_job_from_ir_inplace`), readiness (`_set_readiness`), part select/split, operator edits |
| `vision/factory_pipeline.py` | The orchestrator: stages 5–15, multi-part recursion, join verify/repair, `_keep_the_better_read`, `repair_unbuildable_geometry` |
| `vision/pipeline_a.py` | Pipeline A: classify → parse → ink → constraint graph → IR |
| `vision/dispatch.py` | Input classification (`PHOTO` / `VECTOR_PDF` / `SCANNED_DRAWING` / `UNKNOWN`) |
| `vision/engineering_parser/` | Deterministic parser: dimensions, title block, part family, bends, circles, ink faces/dimensions, hole symbols, parts on page |
| `vision/factory_ocr.py` | OCR calls, rescue, stamps |
| `vision/page_triage.py` | One small Qwen question per page |
| `vision/factory_conductor.py` | E4B plan (`plan_factory_extraction`) |
| `vision/part_crops.py`, `vision/view_crops.py` | Part crops (on), view crops (off) |
| `vision/pixelrag_doc.py`, `doc_vision_markdown.py` | Doc lane |
| `vision/extract_sketch_qwen9b.py`, `sketchir_grammar.py` | VLM extraction under a JSON schema |
| `vision/ir_self_consistency.py`, `undeclared_features.py` | Make the VLM answer agree with itself |
| `vision/qa_review.py` | `qa_reverify` with Gemma 26B |
| `vision/skills/*.md` | Prompts ("skills") for extraction, reverify, doc markdown |
| `kernel/factory_kernel/ir.py` | SketchIR schema (pydantic) |
| `kernel/factory_kernel/hole_pattern.py`, `perimeter_holes.py`, `ink_holes.py`, `hole_normalize.py`, `feature_cap.py` | Everything about holes |
| `kernel/factory_kernel/constraint_graph.py`, `ir_from_constraints.py`, `dimension_binding.py`, `dimension_chain.py` | From evidence to IR |
| `kernel/factory_kernel/merge.py` | OCR numbers win; thickness laws |
| `kernel/factory_kernel/page_catalog.py`, `part_catalog.py`, `page_report.py`, `multi_body.py` | Pages and parts |
| `kernel/factory_kernel/verify.py`, `clarify_policy.py`, `standing_notes.py`, `qa_drawing.py` | Judging |
| `kernel/factory_kernel/cad_j_repair.py` | Repair operators |
| `kernel/factory_kernel/resolve.py`, `emit_openscad.py`, `emit_cadquery.py`, `emit_dxf.py` | Emit |
| `kernel/factory_kernel/trace*.py`, `stage_graph.py` | Per-job trace |
| `kernel/factory_kernel/switches.py` | Per-job A/B switch overrides |
| `render/`, `compile/` | The two CAD sidecars |
| `eval/` | Corpus gates (STL pairs, sheet truth, A/B) |

---

# 3. The brief flowchart

```mermaid
flowchart LR
  A["① Receive<br/>upload → job (202)"] --> B["② Read the print<br/>pages → OCR → page triage"]
  B --> C["③ Understand the part<br/>split parts · parse · ink · holes"]
  C --> D["④ Propose & check<br/>VLM looks · assemble · verify · repair · 26B QA"]
  D --> E["⑤ Build & show<br/>SketchIR → SCAD / STEP / DXF → 3D + readiness"]
  E -. "operator edits (Generate design)" .-> D
  E -. "operator picks another part" .-> B
```

| Phase | Steps | In one line |
|---|---|---|
| **① Receive** | 1–3 | Upload; Core binds the tenant; the Factory API creates a job, answers `202`, and starts a background worker. |
| **② Read the print** | 4–6 | Pages become 200-DPI images; PaddleOCR reads every number; Qwen says what kind of page each is; the catalog decides one part or many. |
| **③ Understand the part** | 7–12 | Plan and crop the part; parse callouts, family and title block; OpenCV finds outline, scale and drawn holes; a constraint graph builds SketchIR (candidate A). |
| **④ Propose & check** | 13–15 | Qwen always proposes; the kernel expands, caps and merges; verify + CAD-J repair; Gemma 26B lists mismatches. |
| **⑤ Build & show** | 16–18 | One SketchIR → OpenSCAD, CadQuery, DXF → STL + STEP; readiness is computed; the browser orbits the STL. |

---

# 4. The full flowchart

Step numbers match `FACTORY-END-TO-END-PIPELINE.md`. Diamonds are decisions; dashed edges are fail-soft
or operator loops.

```mermaid
flowchart TD
  subgraph P1["Phase 1 · Receive"]
    S1["1 · Operator uploads on /factory/sketch<br/>PNG / JPG / WEBP / PDF ≤ 10 MB"]
    S2["2 · Core BE: requireAuth · product = factory<br/>tenant from session (never body)"]
    S3["3 · Factory API :8420 mints job<br/>job.json · 202 Accepted · status=extracting"]
    PW(["Qwen9B prewarm :8009"])
    POLL(["Browser polls every 2 s, ≤ 30 min"])
    S1 --> S2 --> S3
    S3 -.-> PW
    S3 -.-> POLL
  end

  subgraph P2["Phase 2 · Read the print"]
    S4["4 · Rasterize: PDF → page PNGs @ 200 DPI"]
    S5["5 · OCR (PaddleOCR, language=auto)<br/>rescue 0/90/270° · reading-plane wait · Hough circle stamp"]
    D5{"Plane down<br/>and nothing read?"}
    UNAV(["STOP · service_unavailable"])
    S6A["6a · Page triage (Qwen, one look per page)<br/>kind · parts_drawn · has_dimensions · shape"]
    S6["6 · Page catalog + page_report"]
    S4 --> S5 --> D5
    D5 -->|yes| UNAV
    D5 -->|no| S6A --> S6
  end
  S3 --> S4

  D6{"Several parts<br/>and none selected?"}
  S6 --> D6

  subgraph MP["6b · Multi-part recursion"]
    CROP["Detect parts · padded crop per part<br/>attach sheet notes"]
    CHILD["Child pipeline per crop<br/>(steps 7–14 inside) · own trace · child CAD-J"]
    DESC["Place holes described in words<br/>(count is the guard)"]
    CJOIN["combine_page_irs · fair-share text<br/>keep_all_bodies"]
    JV["Verify joined document → repair<br/>(a repair may not cost a body)"]
    CROP --> CHILD --> DESC --> CJOIN --> JV
  end
  D6 -->|yes| CROP

  subgraph P3["Phase 3 · Understand the part"]
    S7["7 · Conductor plan (E4B) · ① catalog · crop part"]
    D7{"OCR sparse / noisy?"}
    S8["8 · Doc lane: Qwen markdown per page"]
    S9["9 · Classify + engineering parser"]
    S10["10 · Ink lane: outline → px_per_mm → holes in mm"]
    S11["11 · Callouts + constraint graph → SketchIR"]
    S12["12 · Merge OCR · bolt repair · verify → candidate A"]
    S7 --> D7
    D7 -->|yes| S8 --> S9
    D7 -->|no| S9
    S9 --> S10 --> S11 --> S12
  end
  D6 -->|no| S7

  subgraph P4["Phase 4 · Propose & check"]
    S13["13 · Qwen3.5-9B extract — every drawing<br/>schema-bounded · self-consistency"]
    D13{"VLM ok?"}
    KEEPA["Candidate A carries on"]
    S14["14 · Assemble: expand · cap · fill · merge<br/>bore · normalize · sheet laws"]
    KB{"VLM read fails verify<br/>but A verifies?"}
    S15["15 · Verify → CAD-J repair (≤3) → 26B QA"]
    S13 --> D13
    D13 -->|yes| S14
    D13 -->|no| KEEPA --> S14
    S14 --> KB
    KB -->|yes: keep A| S15
    KB -->|no| S15
  end
  S12 --> S13
  JV --> S15

  D15{"Entities exist and<br/>nothing blocks geometry?"}
  S15 --> D15
  CLAR(["needs_clarify + optional draft STL"])
  D15 -->|no| CLAR

  subgraph P5["Phase 5 · Build & show"]
    S16["16 · resolve → plan_ops → SCAD / CadQuery / DXF<br/>syntax-checked"]
    S17["17 · OpenSCAD → STL + PNG · CadQuery → STEP"]
    S18["18 · Readiness · browser orbits STL"]
    S16 --> S17 --> S18
  end
  D15 -->|yes| S16

  OP(["Operator in Review"])
  S18 --> OP
  CLAR --> OP
  OP -. "Generate design (PATCH /ir)" .-> S15
  OP -. "select-part / split" .-> S4
```

The route forks only at the diamonds: plane down after **5**; several unselected parts after **6**; thin
OCR after **7**; VLM failure after **13**; a worse VLM read after **14**; nothing emittable after **15**.

---

# 5. The pipeline, step by step

Each step lists **Purpose**, **What happens**, **Models**, **Output**, and **When it goes wrong**. Holes
get their own line where they are touched, because they are where most errors happen.

## Phase 1 — Receive

### Step 1 · Operator uploads a drawing
- **Purpose.** Get the bytes into the product under a Factory session. The cockpit does not draw geometry.
- **What happens.** The operator on `/factory/sketch` picks one of: a local file (PNG/JPG/WEBP/PDF, ≤ 10 MB),
  a verified sample (`GET /samples`, fixtures with known IR), a corpus drawing, or a file already in Factory
  Files. The browser sends raw bytes to Core's `POST /agent/factory/jobs?filename=…` **directly on the API
  host** (`agentApiBase()`), not via the Next.js rewrite, because that proxy drops multi-minute requests.
- **Models.** None.
- **Output.** An authenticated upload request.
- **When it goes wrong.** Empty body → 400. Network down → "upload failed", no job exists.

### Step 2 · Core authenticates and binds the tenant
- **Purpose.** `:8420` is internal and must never be the public door. Only Core knows who the operator is.
- **What happens** (`BE/src/routes/factory.ts`): `requireAuth` (live password session; scoped ops tokens
  cannot mint CAD jobs) → `requireFactoryProduct` (`x-shinrai-product: factory`, else 403) →
  `tenantOf(res)` (tenant from the verified session, **never** from body or query — the cross-tenant wall)
  → the bytes are re-wrapped as `FormData` and forwarded with `X-Shinrai-Tenant` and
  `X-Shinrai-Product: factory`. Every later read uses the same tenant; a mismatch returns **404**, so a job
  id's existence cannot leak. Job ids are regex-checked (`^[0-9a-f]{32}$`).
- **Models.** None.
- **When it goes wrong.** 401 expired session (the FE clears the token and redirects to login) · 403 wrong
  product · 502 sidecar down.

### Step 3 · The Factory API mints the job
- **Purpose.** The fork between foreground and background. Waiting for CAD inside the HTTP request would
  kill the connection.
- **What happens** (`POST /jobs`):
  1. Optional `X-Factory-Switches` header (per-job A/B settings) is rejected with 403 unless
     `FACTORY_ALLOW_SWITCH_OVERRIDES=1` — an eval tool, never a customer lever.
  2. A 32-hex uuid is minted; `FACTORY_DATA_DIR/<id>/` is created; `job.json` and the source file written
     (atomically, temp file + `os.replace`, so a poll never reads a half-written file).
  3. Over 10 MB → `failed` / `upload_too_large` → 413 (the record is kept for inspection).
  4. `status=extracting`, `readiness=draft`, `tenant_id` set.
  5. Two background tasks start: `prewarm_factory_vlm()` (loads Qwen3.5-9B so extraction never waits on a
     cold model; must never fail or delay the upload) and `_run_upload_pipeline()` which owns steps 4–18,
     under a concurrency semaphore and a `FACTORY_PIPELINE_TIMEOUT` of **1800 s**.
  6. `202 Accepted` with the `JobRecord`.
- **Background model.** No queue, no Redis. The worker lives in the process. If `:8420` restarts,
  `_fail_orphaned_jobs` marks in-flight jobs `failed` with `worker_restarted_before_completion`.
- **Foreground.** `waitForFactoryJob` polls `GET /agent/factory/jobs/:id` every 2 s for up to 30 min, with
  up to 8 retries on transient errors, until `ready`, `needs_clarify` or `failed`.
- **Models.** Qwen prewarm only.

## Phase 2 — Read the print

### Step 4 · Rasterize pages
- **Purpose.** Every vision and OpenCV lane needs pixels on a known grid, so millimetres-per-pixel is stable.
- **What happens** (`_image_paths_for_job`): an image upload *is* page 1. A PDF is rendered page by page at
  `FACTORY_SKETCH_RENDER_DPI` (**200**) via ingest `:8209/render` (pypdfium2 — `pdftoppm` is GPL and not
  shipped), with a local pypdfium2 fallback. Files are `{stem}-pageN.png`. Pages are capped by
  `FACTORY_MAX_SKETCH_PAGES`. Page 1 is remembered as the "CV page" for the circle stamp and the silhouette
  mask, unless a crop later replaces it.
- **Models.** None.
- **When it goes wrong.** Render sidecar down → local fallback. Unreadable PDF → `failed`.

### Step 5 · OCR — the printed numbers
- **Purpose.** Every millimetre we trust must come from print. Models are never allowed to overwrite a
  printed Ø.
- **What happens** (stage `DRAWING_UNDERSTANDING`):
  1. **Language `auto`.** PaddleOCR-japan does not *read* Latin text, it *transliterates* it into
     look-alike kana/kanji at high confidence (`t3.2` → `ł3.2`, `5φ穴` → `Ｓゃ穴`). A drawing is mostly
     digits, Ø, R, t and material codes, so `auto` runs the Japanese pass and then **one** Latin re-read
     when the page reads non-Japanese, keeping it only if it covers the page.
     (`FACTORY_DIRECT_OCR_LANGUAGE=auto`.)
  2. **Ingest OCR.** `ingest_sketch` posts the PDF or PNG to `:8209`, namespaced by tenant and product.
     Returns `chunks[]` (text) and `regions[]` (text + bbox + page). A page ledger records which pages
     actually produced characters.
  3. **Direct rescue.** If ingest returns almost nothing, the OCR service is called directly at 0°, 90° and
     270° (faxes arrive rotated), enriching both text and boxes. Boxes matter: without them dimension
     binding and extent bands have nothing to work with.
  4. **Reading-plane wait.** If still empty, the pipeline asks whether the *services* are down
     (`services_down()`) and waits up to `FACTORY_READING_PLANE_WAIT_S` (240 s) for them to heal, then
     retries. Still down → `service_unavailable` ("retry later"), **not** "this drawing has no geometry".
  5. **Hough circle stamp.** OpenCV `detect_circles` on page 1 → `metadata.cv_circle_count`. A topology
     backstop ("were there circles?") to challenge a VLM that under-counts — not a hole list.
  6. **Sheet notes on a crop.** When this step runs for a crop of one part, the page's full OCR is
     appended as `[sheet notes]`, because notes like `穴は13φ` or `t3.2` are written once for the whole sheet.
  7. **Ledger.** `source_pages = {expected, read, unread, complete, lane, pixelrag_deferred}`.
- **Models.** PaddleOCR (not a CAD model). OpenCV Hough.
- **Holes.** We now know the printed hole *numbers* — count, Ø, キリ/リーマ, slots — not their positions.
- **Output.** `ocr_text`, `regions[]`, `source_pages`, `cv_circle_count`.
- **When it goes wrong.** Multi-page with unread pages → hard `source_pages_unread`. Empty on a live plane →
  `vision_degraded`; the pipeline still does not invent text.

### Step 6a · Page triage — one small look per page
- **Purpose.** Text alone misclassifies exactly the pages that matter: an unreadable fax page scores as
  "document", and the job then claims there is no drawing.
- **What happens** (`vision/page_triage.py`, `FACTORY_PAGE_TRIAGE=1`): Qwen is shown each page and asked a
  deliberately **small** question — `{kind, parts_drawn, has_dimensions, shape}`. (Measured rule: ask for two
  numbers and you get two numbers; ask for a drawing and you get a guess.) A `form` that draws a dimensioned
  part counts as a drawing. The answer is **upgrade-only**: it can promote a page to `drawing`, never demote
  one the text already read as a drawing. Recorded as `kind_source: text | looked`.
- **Recorded but not acted on by default:**
  - `parts_drawn` → `page_report.pages[].parts_drawn` and `source_pages.parts_disagreement`
    (`FACTORY_PARTS_DRAWN_VETO=0`; when on, it can only *withhold* an ink split, never create one).
  - `shape` (`flat_plate`, `disk`, `shaft`, `bent_sheet`, `l_bracket`, `box_or_tray`, `other`) →
    `source_pages.family_disagreement` (`FACTORY_FAMILY_FROM_VISION=off`; `fill` answers only where the text
    says UNKNOWN; `on` lets the look win).
- **Models.** Qwen3.5-9B. Fail-soft: any error → no opinion.

### Step 6 · Page catalog — one part or many
- **Purpose.** A three-page PDF can be three views of one bracket or three different parts. Mixing them
  breaks measurements (one sheet came back 51.7 % wrong; each page alone reads exactly right).
- **What happens.**
  1. `build_page_report` captures every page's text **before** any narrowing, so nothing on page 5 becomes
     invisible once page 2 is chosen. It rides inside `source_pages` so it reaches `ir.metadata` on every exit.
  2. `detect_parts_on_page` looks for several parts on one page (not a text block, not overlapping,
     comparable size, side by side). The sheet's own ①② numbering outranks the geometric guess.
  3. `build_page_catalog` + `pages_are_one_part`: same stated overall size → views of one part;
     different → different parts.
  4. Branch:
     - **Several parts, none selected** → the multi-part recursion (6b, fully described in §8).
     - **A part/page locked** (`selected_part_id` / `select-part`) → OCR, regions, images and the doc-lane
       input are narrowed to that page only (the PNG, not the whole PDF, or the doc lane silently undoes the
       split).
     - **One part, several views** → all pages stay together for view fusion and bend evidence.
- **Models.** None beyond 6a.
- **Output.** Scoped inputs, or (from 6b) a joined document that goes straight to step 15.

## Phase 3 — Understand the part

### Step 7 · Mechanical understanding — plan, catalog, crop
- **Purpose.** Know what *kind of job* this is before spending GPU: a plate, a shaft, an L, a hopper, a
  multi-① sheet, a hand-drawn part on an order form (which is **not** a stop).
- **What happens** (stage `MECHANICAL_UNDERSTANDING`):
  1. Document context: material, gauge (`t=`, `3.2t`), quantity, part name, finish.
  2. **Conductor** (`plan_factory_extraction`, E4B on `:8004`, ~12 s, `FACTORY_CONDUCTOR=1`): from OCR text,
     page count and filename only (no image) → `{worker, complexity, part_family, max_vision_pages}`. The page
     cap stops a 12-page fax from sending 12 images to Qwen. Down → keyword heuristics.
  3. **Part catalog** (`extract_part_catalog`): ①②③ labels.
  4. **No selection on a multi-part sheet** → model the **largest located** part (the sheet's main subject),
     flagged `multi_part_autoselected` so it cannot be `quote_ready` until confirmed. Labels that cannot be
     located on the page are not treated as parts.
  5. **Part crop** (`FACTORY_PART_CROPS=1`): `locate_catalog_on_page` uses markers + ink + OCR boxes; the PNG
     is cropped and every OCR bbox shifted into crop coordinates. Every later lane reads the crop, so part
     ②'s `4-φ9` cannot leak into part ①.
  6. An invalid selection → `invalid_part_selection`, never silently a neighbour.
- **Models.** E4B (plan only).

### Step 8 · Doc lane (only when OCR is thin)
- **Purpose.** PaddleOCR is the first text source, not always a complete one (φ read as の, collapsed PCD or
  `t=` callouts, missed キリ). This lane recovers **text**; it does not place anything.
- **When.** Skipped on a clean OCR read. Runs when OCR is sparse/noisy, or Pipeline A underfit.
- **What happens** (`FACTORY_DOC_LANE=pixelrag`): Qwen3.5-9B reads each page into markdown (Unlimited-OCR 3B
  is the other half of PixelRAG where deployed; this deployment points it at an unroutable address and the
  code short-circuits it, so the lane is Qwen-only). Pages are capped by
  `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES` (12). **Loop guard:** a page that repeats itself has stopped reading
  (a looped page once invented a staircase outline). Pages are read greedily on purpose, but greedy decoding
  loops by construction, so a looped page gets **one** re-read at `FACTORY_DOC_LOOP_RETRY_TEMPERATURE` (0.2).
  If it loops again, the markdown is discarded and the poorer but honest OCR is kept (`doc_lane_looped`).
  The result extends `ocr_text` and is recorded as `doc_lane`, `doc_pages`, `doc_chars`.
- **Models.** Qwen3.5-9B.

### Step 9 · Pipeline A — classify and parse
- **Purpose.** Deterministic reading first; the VLM always looks afterwards. Pipeline A produces a
  *candidate*, never the final answer on its own.
- **What happens.**
  - **Classify** (`dispatch.py`): `PHOTO`, `VECTOR_PDF`, `SCANNED_DRAWING`, `UNKNOWN`. A label on the job
    (`dispatch_kind`), never a refusal. A vector PDF keeps exact segments for the ink lane.
  - **Engineering parser** (`engineering_parser/`): line density, view frames and title-block box;
    dimensions from OCR (φ, W×H, `t=`, chains, radii, angles); title block (material, part no., revision,
    scale); **part family** — plate, disk, shaft, L-profile, hopper, tray (`classify_part_family`) — which
    decides extrude vs revolve vs bend; bend spec when forming evidence exists; a title-block zoom re-read
    so `SPHC 3.2t` is not missed (`FACTORY_MATERIAL_REREAD=1`). Vertical-text and callout re-reads are off.
- **Models.** None.
- **Holes.** Callout strings become structured dimensions (count, Ø, kind). Positions are still unknown.
- **Output.** `DrawingParseResult`.

### Step 10 · Ink lane — outline, scale, drawn holes (OpenCV)
- **Purpose.** A number without a position is not evidence, and a pixel circle without mm/px cannot become a
  millimetre hole. On most real sheets hole positions are **drawn**, not tabulated.
- **What happens, in order:**
  1. **Outline** (first hit wins): vector PDF segments → the face enclosed by *thick* (JIS heavy) lines
     (`ink_faces`, filter by line **weight**, not darkness) → contours. The outline is saved as the
     silhouette mask used later in review.
  2. **Scale** (`dimension_binding`): dimension lines + extension lines → spans → `px_per_mm`. Width/height
     come from the outline's dimension bands, then from dimension lines (`ink_span`, rank 5). Picking "the two
     largest numbers on the sheet" is impossible by construction. A side view can supply depth; a `t=` that
     disagrees is a soft question, not a cube.
  3. **Holes** — circular voids inside the face → else drawn hole symbols (ring + centre cross,
     `FACTORY_HOLE_SYMBOLS`, off) → else Hough circles. The face is not a gate: without it, holes are still
     looked for inside the outline's box.
  4. **Pixels → mm** (`holes_from_ink`): no scale → no holes (`no_scale`, never guess). Centre must be inside
     the outline; image y is flipped to kernel y-up. `Ø = (2·r_px + stroke_px) / px_per_mm`. Drop anything
     outside the frame, under 2 px or under **1 mm** (glyph counters). If a printed Ø agrees within **15 %**,
     OCR owns the diameter (`diameter_source: ocr_callout`) and ink owns the position. A count mismatch with
     the callout is a note, never a silent pick.
- **Models.** None.
- **Output.** Extent binding, outline sidecar, `px_per_mm`, `InkHoles` (features + notes).

### Step 11 · Callouts + constraint graph → SketchIR
- **Purpose.** Turn numbers and marks into a solid description the emitters can build.
- **What happens.**
  1. **Callout parsing** (`hole_pattern.py`) — see the full table in §7: counted φ (`4-φ9`, `6-の9`),
     grids (`2×3-φ6` is a hole grid, not a 2×3 plate), drill/ream (`2-6.6キリ`, `3-8リーマ`, Ø 0.5–50 mm or
     refused), stated bores (`穴は13φ`, and the doc lane's English `Hole: 13 φ`), slots (`長穴 10×20`),
     pitch/offset/P.C.D/start angle, and perimeter patterns in words (`perimeter_holes.py`).
     `expected_hole_count` is derived here (`feature_cap.py`).
  2. **Constraint graph** (`constraint_graph.py`): nodes are linears, diameters, thickness; edges are pitch,
     offset, equal-Ø. A missing pitch goes on a worklist (`hole_pattern_unresolved`), not a crash.
  3. **`ir_from_constraints`** builds the first SketchIR: family (from parser + graph — *not* "many Ø ⇒ shaft",
     because panel drawings list hole diameters); ops (extrude / `sheet_bend` / revolve, add or cut; a bend
     without forming evidence is flattened back to a plate); `features[]` — text-solved pattern centres win,
     otherwise ink holes are attached; 長穴 become slot features.
- **Models.** None.

### Step 12 · Merge, CV, verify → candidate A
- **Purpose.** Put the OCR numbers onto the IR, repair bolt circles, and score candidate A.
- **What happens.**
  - **Merge** (`merge.py`): OCR overwrites conflicting numbers; W×H is oriented by the drawn shape (no
    660×495 transposition); `SPHC 3.2t` is thickness, but an outline "Height: 340" is not (the old "cube bug",
    fixed by `harvest_sheet_thickness` / `sanitize_plate_extrude`).
  - **Live CV + bolts:** `repair_disk_bolts_from_ocr` adds flange bolt holes from OCR. The same function runs on
    the VLM route so neither route can skip bolts.
  - **Verify + drawing parity:** `verify.py` and `qa_drawing_parity` score the candidate.
- **This step does not decide whether the VLM runs.** Every drawing goes to step 13.

## Phase 4 — Propose & check

### Step 13 · Vision model — topology proposal (every drawing)
- **Purpose.** Some sheets have no solvable pattern, weak ink, no scale, or a family Pipeline A cannot name.
  The model can still propose "a plate with a bolt circle". It never owns millimetres.
- **What happens.**
  1. Pages chosen by the conductor's cap. View crops off.
  2. **Qwen3.5-9B extract** (`extract_sketch_qwen9b.py`) with `response_format: json_schema` and **bounded
     arrays** (this is what stops the 152-hole runaway). The prompt (`vision/skills/cad_extraction.md`)
     teaches SketchIR v2: paths, add/cut, patterns as **one** feature. Whether the schema was enforced,
     refused or ignored is recorded (`grammar`, `schema_violations`).
  3. **Self-consistency** (`ir_self_consistency.py`, `undeclared_features.py`). 29 of 40 stored answers named
     an id they never declared. Two different faults:
     - A **naming slip** (`plate.t` when the entity is called `outline`) is renamed **only when exactly one
       entity could be meant**.
     - A **feature measured but dropped** (four cut ops and five dimensions for `h1..h4`, `features: []`) is
       **asked for**: a small follow-up question locates those ids only — the first pass's Ø wins, the centre
       must be strictly inside the outline, the model cannot introduce new features
       (`FACTORY_LOCATE_UNDECLARED=1`).
  4. Best-of-N (off at N=1), past-job RAG as reference only (off), EUD multipass (off).
  5. If Qwen fails and it is allowed, a warm Gemma 26B retry. Factory never cold-starts the 26B.
- **Models.** Qwen3.5-9B (required); Gemma 26B retry only when allowed and warm.
- **Holes.** Features carry `source: vlm`, `status: proposed`, `position_source: vlm_proposed`.
- **When it goes wrong.** Invalid/empty → candidate A continues. Both fail → `vision_degraded` / `no_entities`.

### Step 14 · Assemble — the hole-cleanup spine
- **Purpose.** Raw model JSON is not buildable. The A and VLM routes rejoin here.
- **What happens, in order:**
  1. **Expand patterns** (`expand_pattern_features`): a VLM `2×3-φ6` or `bolt_circle` becomes concrete holes.
     Pipeline A's holes are not re-expanded (would duplicate).
  2. **Feature cap** (`feature_cap.py`): remove duplicates, holes outside the outline, and overruns vs the
     callout count (the 152-hole runaway becomes 5). Pipeline A's evidence-based holes are not capped.
  3. **Fill named holes:** holes the VLM dimensioned but never listed are created, Ø from the page that named
     them.
  4. **Merge again:** OCR still wins; the orientation and gauge laws are re-applied.
  5. **Inner circle → bore:** a circle inside the profile that no op uses is a through-hole, not a body.
  6. **Normalize on the plate** (`normalize_holes_in_plate`): into the plate frame, rows moved off false
     midlines, pitch not mistaken for a coordinate, `holes_off_plate` counted.
  7. **Sheet laws:** a dimension chain that contradicts the claimed W/H → hard question (no silent resize);
     R callouts → corner arcs; disjoint extra bodies dropped; ink outline preferred over a wrong model path;
     each profile keeps **its own** `t=` (a 3.2 / 10 / 3.2 sheet does not become t=10 everywhere); cuts stay
     cuts.
  8. **Keep the better read** (`_keep_the_better_read`, in the public wrapper every exit passes through):
     a clean assembled read is never replaced; Pipeline A wins only when the finished VLM read fails verify and
     A's passes. Stamped `kept_pipeline_a_over_vision`. A joined document is never swapped for one child.
- **Models.** None.

### Step 15 · Mechanical review — verify, repair, QA, emit-or-ask
- **Purpose.** The assembled IR is still a proposal. Check it against the sheet's own laws, repair what is
  mechanically obvious, let the 26B look, then decide.
- **What happens.**
  1. **Verify** (`verify.py`): hole count vs callouts and vs the reader's own dimensions (counted per missing
     feature, not per dimension), holes off the plate, hole Ø vs stock and thickness, topology, thickness vs
     W/H, bend honesty, `path_geometry_invalid` (fail-closed), dimension targets, re-projection vs the
     silhouette (advisory). Score = `max(0, 1 − 0.25·errors − 0.1·issues)`; `ok` means no error-severity
     issues. See §6 for why the score must not be read alone.
  2. **CAD-J repair** (`cad_j_repair.py`, ≤ 3 loops, `FACTORY_CAD_J_REPAIR=1`). Operators, in order, each
     only when its complaint is present:
     `arc_to_chord` → `outline_exceeds_extent` → `self_crossing_outline` → `bend_l_profile` →
     `dimension_match` → `perimeter_holes` → `hole_count`. Perimeter placement is asked before `hole_count`
     because a chain-located frame is better evidence than a row. A repair is kept only if
     `repair_verifies_better` (higher score, or it retired a hard issue and added nothing undeclared).
     `perimeter_holes` is also offered on its own terms whenever the sheet states a pattern the part lacks.
  3. **Gemma 4 26B QA** (`qa_reverify`, `:8003`, `FACTORY_QA_REVERIFY=1`): up to 4 page images + spec + OCR →
     a list of mismatches. It **never edits geometry**. Timeout → no mismatches.
  4. **Clarify policy** (`clarify_policy.py`): soft codes (hole position, tap, chamfer, material, finish,
     tolerance, `*_note`, `*_advisory`) allow best-estimate CAD; hard codes (multi-part, chain sum mismatch,
     outline rebuilt, gauge unread, page autoselected …) and **any unknown code** block `quote_ready`.
  5. **Emit or ask** (`_finalize_job_from_ir_inplace`): entities exist and nothing blocks geometry → emit
     (under review if dirty). Otherwise `needs_clarify`, with a draft STL when possible so the Review viewport
     is not empty. Outage codes → `failed`.
- **Models.** Gemma 26B (looks only).

## Phase 5 — Build & show

### Step 16 · CAD generation — three emitters
- **Purpose.** Turn JSON into programs, deterministically. Same SketchIR → same bytes.
- **What happens** (status `emitting`):
  1. `resolve()` applies evidence rank into an ephemeral resolved model; operator edits outrank everything.
  2. `plan_ops()` splits base / adds / cuts. `UnsupportedOp` fails closed — a hole is never silently dropped.
  3. Three programs: **OpenSCAD** `model.scad` (`difference()` of cylinders / slot hulls), **CadQuery**
     `build.py` (B-Rep cuts, AP242 prelude), **DXF** `profile.dxf` (outline, HOLES layer, bend-allowance flat
     pattern).
  4. Syntax check before any sidecar (OpenSCAD parse, Python `ast.parse`). Failure → `scad_compile_failed` /
     `cadquery_compile_failed` → `failed`, no 3D.
  5. `ir.json`, JA/EN spec text and tolerance table are written.
- **Models.** None.

### Step 17 · Sidecars — STL and STEP
- **What happens** (status `rendering`): OpenSCAD `:8421` → `preview.png` (800×600) + **`model.stl`**
  (120 s timeout, local fallback). CadQuery `:8422` (`FACTORY_COMPILE_ENABLED=1`) → **`model.step`** (AP242,
  AP214 fallback) + bounds and volume into `geometry_metrics` (180 s). An optional mesh-preview GLB never
  blocks anything.
- **When it goes wrong.** No STL or no STEP → not `quote_ready`. Never a placeholder cube.

### Step 18 · Readiness and the 3D view
- **Readiness** (`_set_readiness`, server-side only):
  - `status=ready` without an STL → downgraded to `needs_clarify` + `emit_empty`.
  - **`quote_ready`** only if `status=ready`, verify clean, no hard clarify or review notes, **and** all four
    of `model.scad`, `model.stl`, `model.step`, `profile.dxf`.
  - `review_required` if emitted under review, autoselected a part, has standing notes, or verify is dirty.
  - `operator_confirmed` alone never unlocks a quote.
- **Frontend.** `FactoryCadViewport` fetches `GET /agent/factory/jobs/:id/stl` through Core (tenant-bound)
  and Three.js orbits it (iso / top / front / right). STEP/DXF downloads appear only on `quote_ready`.

---

# 6. Data model

## SketchIR (`kernel/factory_kernel/ir.py`)

```text
SketchIR
├─ schema_version, units (mm), view
├─ entities[]        rect · circle · polygon · path (line/arc segments) · line · arc      ← 2D geometry
├─ dimensions[]      linear · diameter · radius · semantic  (value, target "e1.w", tolerance, source)
├─ features[]        hole · rect_cutout · semantic (slot, obround, counterbore, tapped …)
├─ relationships[]   concentric, tangent, parallel … (advisory)
├─ ops[]             extrude · revolve · sheet_bend · loft · sheet_tray   (profile → entity id, add | cut)
├─ annotations[]     note · correction · qty · material · finish (handwriting / red-pen layer)
├─ manufacturing     material, finish, tolerance, GD&T, heat treatment, threads, revision, part no.
├─ parts[] + selected_part_id     part catalog (①②③)
├─ views[] + correspondences[]    which view each entity came from; same feature in two views
├─ clarify[]         {code, message_en, message_ja}
└─ metadata{}        source_pages, page_report, dispatch_kind, doc_lane, cv_circle_count, verify_report …
```

Validation is strict: every op's `profile` must name an existing entity, entity ids are unique, holes have a
positive Ø. **A value outside a closed set invalidates the whole IR** (the job ships no geometry), so every new
literal must be added to the schema.

### Where a hole's centre came from — `position_source`

| Value | Meaning | Strength |
|---|---|---|
| `read` | A printed coordinate, a chain, or a pattern expanded from a printed P.C.D + count | Strongest |
| `margin_pitch_chain` | The sheet's margin + pitch + margin sums to the overall span | Strong |
| `pitch_centred` | Pitch read, row centred on it | Medium |
| `snapped` | Moved onto the plate because the read position fell outside | Medium |
| `vlm_proposed` | The vision model supplied it (measured: 1 in 17 within 2 %) | Weak |
| `chain_grid` | Two chains crossed — the intersections are our arithmetic | **Laid out** |
| `callout_layout` | Count and size read, places not | **Laid out** |
| `midline_default` | Nothing located it; spaced along the midline | **Laid out** |

"Laid out" positions are placeholders for a human and always keep the job in review.

## JobRecord (`api/main.py`)

`id`, `status` (`pending` · `extracting` · `emitting` · `rendering` · `ready` · `needs_clarify` · `failed`),
`readiness` (`draft` · `review_required` · `quote_ready`), `tenant_id`, `errors[]`, `clarify[]`, `ir`,
`scad`, `cadquery`, `step_available`, `dxf_available`, `mesh_available`, `verify_report`, `spec_text`,
`tolerance`, `doc_lane` / `doc_pages` / `doc_chars`, `artifact_state`, `geometry_metrics`, `part_catalog`,
`selected_part_id`, `parent_job_id` (for split children), `switches`, and the computed
`blocking_clarify_codes`.

## VerifyReport

`{ok, part_family, issues[{code, message_en, message_ja, severity}], score, reprojection}`.
`score = max(0, 1 − 0.25 × errors − 0.1 × all issues)`.

> **A verify score is not monotonic in reading quality (L-018).** A job that read almost nothing (367
> characters, no doc lane) scored 0.9 because nothing could contradict it; the same code on 4000 characters
> scored 0.55 with one honest complaint. Always record OCR length, doc-markdown length and lane beside a score,
> and compare **geometry** when they differ.

---

# 7. Holes, end to end

| Step | What happens to holes |
|---|---|
| 5 | Printed numbers read (count, Ø, キリ, リーマ, 長穴). `cv_circle_count` stamped. |
| 6 / 7 | Crops keep each part's callouts separate; sheet notes (`穴は13φ`) attached to crops. |
| 6b | Perimeter patterns described in words are placed after the children, before the join. |
| 9 | Callouts become structured dimensions. |
| 10 | Drawn holes found in pixels and converted to mm; OCR Ø wins within 15 %. |
| 11 | Patterns solved from text (pitch grid, centred row, P.C.D) win; else ink holes attached; slots created. |
| 12 | Flange bolt circles repaired from OCR. |
| 13 | The VLM proposes holes or patterns (never owns Ø); dropped-but-measured holes are located. |
| 14 | Expand → cap → fill → bore → normalize on the plate. |
| 15 | Count, off-plate, Ø vs material checked; `perimeter_holes` then `hole_count` repairs. |
| 16 | Holes become boolean cuts (SCAD cylinders, CadQuery B-Rep cuts, DXF HOLES layer). |
| 18 | The operator counts the holes in the 3D view against the sheet. |

### Callouts the parser understands

| Callout | Example | Meaning |
|---|---|---|
| Counted φ | `4-φ9`, `6-の9`, `$13` | N holes of that Ø (φ as OCR often mangles it) |
| Grid | `2×3-φ6` | 2×3 grid of Ø6 — not a 2×3 plate |
| Drill / ream | `2-6.6キリ`, `3-8リーマ` | Counted holes without φ; Ø must be 0.5–50 mm |
| Stated bore | `穴は13φ`, `穴は13％`, `5φ穴` | All holes are that size (`φ5穴` is a diameter, not a count) |
| Stated bore (English) | `Hole: 13 φ` | The doc lane translates; sometimes the only surviving statement of size |
| Count in words | `12 holes arranged…` | Reported (`holes_described_not_placed`), never built on its own |
| Slot | `長穴 (10×20)`, `2-長穴 10×20` | Obround slot feature |
| Perimeter in words | `74 \| 80 \| 80 \| 74`, `Top row: 3 holes`, `Corners are not occupied` | Chains that sum to a side locate stations; if they cannot produce exactly the stated count, nothing is placed |
| Pattern extras | pitch X/Y, offset, centred, P.C.D, start angle | Enough to solve centres without ink |

---

# 8. Multi-part documents, end to end

A sheet or document that draws several parts is handled by a **recursion**, not by extra steps:

1. **Detect** (step 6). Parts on different pages (different stated overall sizes) or several parts on one
   page (`detect_parts_on_page`). The sheet's ①② numbering wins over the geometric guess.
2. **Crop.** Each part is cropped with a **45 % pad** (`PART_CROP_PAD_FRAC`) — its dimension chains and `x 4`
   are drawn in the white around it — clamped at the midline between neighbours.
3. **Child pipelines.** Each crop runs as a child of the orchestrator with `sheet_text` = that page's full OCR,
   so steps 7–14 happen inside each child. Each child writes its own trace to
   `{job}/children/<part-id>/trace/` and gets the same CAD-J repair a single-part job gets
   (`_repair_child_page`), using its own page's doc-lane text (that is where `曲げ` usually lives).
4. **Described holes.** After all children return, `_place_described_holes` places perimeter patterns, because
   the chains (one crop) and the bore size (another page) never coexist inside a single child.
5. **Join.** `combine_page_irs` lays the parts out side by side, keeps every body (`keep_all_bodies`), carries
   each page's text into the joined IR with a **fair share** of the 4000-character budget (so later pages are
   not starved), and names parts `page-01`, `page-01b`, … to match `GET /parts`.
6. **Verify and repair the join last** (`_verify_joined_document`, `_repair_joined_document`). Child reports
   are stale by then. A repair may **not reduce the body count** — for four parts side by side the cheapest way
   to answer a complaint about part three would be to delete part three.
7. The joined document enters at **step 15**, carrying `pages_modelled` (hard: not a single quoted part until
   the operator says so).

The operator can then `POST /jobs/:id/select-part` (re-read one part from step 4) or `POST /jobs/:id/split`
(one child job per part).

---

# 9. The operator loop

| Action | Endpoint | Re-enters at | What it does |
|---|---|---|---|
| View parts | `GET /jobs/:id/parts` | — | Every modelled body, labelled |
| Select a part | `POST /jobs/:id/select-part` | 4 | Full re-read with that part locked |
| Split | `POST /jobs/:id/split` | 3 (new jobs) | One child job per part (`parent_job_id`) |
| Edit and **Generate design** | `PATCH /jobs/:id/ir` | 15 | Stale verify report stripped; full re-verify → re-emit |
| Instruct (copilot) | `POST /jobs/:id/instruct` | 15 | Deterministic IR patch, not a chat model |
| Edit one element | `PATCH /jobs/:id/elements/:eid`, `POST /jobs/:id/elements` | 15 | Element-level HITL edits, stamped operator (rank 6) |
| Validate every element | `POST /jobs/:id/validate` | 15 | Operator validation; can force emit if geometry is emittable |

Customer handwriting, notes and crossed-out corrections are kept as `annotations[]`, separate from geometry,
and surfaced for the operator to confirm.

---

# 10. API reference (Factory sidecar `:8420`)

All job routes require `X-Shinrai-Tenant` (set by Core) and return 404 on a tenant mismatch.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness + dependency status |
| GET | `/samples`, `/samples/{id}/image` · POST `/samples/{id}/job` | Verified samples |
| GET | `/corpus`, `/corpus/{slug}/source` · POST `/corpus/{slug}/job` | Eval corpus |
| POST | `/jobs` | Create a job from an upload (step 3) |
| POST | `/jobs/from-ir` | Create a job from a given SketchIR |
| GET | `/jobs/{id}` | The JobRecord (what the browser polls) |
| GET | `/jobs/{id}/ir`, `/scad`, `/cadquery`, `/engineering-ir` | Model sources |
| GET | `/jobs/{id}/source`, `/preview`, `/stl`, `/mesh`, `/step`, `/dxf` | Files |
| PATCH | `/jobs/{id}/ir` | Operator edit → re-verify → re-emit |
| GET · POST | `/jobs/{id}/parts`, `/select-part`, `/split` | Multi-part |
| POST | `/jobs/{id}/instruct`, `/validate` · PATCH/POST `/elements` | Operator edits |
| GET | `/jobs/{id}/audit` | Audit trail |
| GET | `/jobs/{id}/trace`, `/trace/report`, `/trace/ir/{version}`, `/trace/rerun-plan` | Stage trace |
| GET | `/jobs/{id}/dual-path`, `/review` | Candidate A vs VLM comparison, engineering review |
| GET | `/corpus/review`, `/corpus/capability` | Corpus-level views |

The browser never calls `:8420`; it calls Core's `/agent/factory/jobs/...`, which proxies.

---

# 11. Files on disk per job

Under `FACTORY_DATA_DIR/<job_id>/`:

| File | Written by | Content |
|---|---|---|
| `job.json` | 3 onward | The JobRecord (atomic writes) |
| `<source file>` | 3 | The upload |
| `<stem>-pageN.png` | 4 | Rendered pages; crops alongside |
| `trace/` | every stage | Stage trace, IR versions, raw model answers (`extraction_record`) |
| `children/<part-id>/trace/` | 6b | Each child part's own trace |
| `ir.json` | 16 | Final SketchIR |
| `model.scad`, `build.py`, `profile.dxf` | 16 | The three programs |
| `preview.png`, `model.stl` | 17 | OpenSCAD outputs |
| `model.step` | 17 | CadQuery output |

---

# 12. Tracing and debugging

The trace (`FACTORY_TRACE=1`) records the pipeline in ten bilingual stages (`kernel/factory_kernel/trace.py`),
in pipeline order so the report can find the earliest root cause:

| Stage id | EN | JA |
|---|---|---|
| `drawing_understanding` | Drawing Understanding | 図面理解 |
| `mechanical_understanding` | Mechanical Understanding | 機械的理解 |
| `base_feature` | Base Feature | 基本フィーチャ |
| `feature_recognition` | Feature Recognition | フィーチャ認識 |
| `dimension_assignment` | Dimension Assignment | 寸法割当 |
| `relationship_constraint` | Relationship & Constraint | 関係・拘束 |
| `cad_planning` | CAD Planning | CAD計画 |
| `cad_generation` | CAD Generation | CAD生成 |
| `mechanical_review` | Mechanical Review | 機械レビュー |
| `hitl` | Operator Review | オペレーター確認 |

Useful habits:
- Read `trace/` or re-post a page to ingest to see the real OCR tokens — the job's stored `ocr_text` is
  truncated.
- A job stuck in `extracting` usually means a reader (OCR / Qwen) went away.
- **A degraded model tunnel gives stable, repeatable wrong geometry that looks exactly like a code
  regression.** Restart it before bisecting; the sweep script marks any job that spans a tunnel drop SUSPECT.
- Run measurements one at a time (the model plane is single-slot).

---

# 13. Settings reference (main switches and defaults)

| Setting | Default | Effect |
|---|---|---|
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | `fugu_legacy` is the rollback |
| `FACTORY_PIPELINE_TIMEOUT` | `1800` s | Worker wall clock |
| `FACTORY_DATA_DIR` | `/tmp/factory-jobs` | Job directory root |
| `FACTORY_SKETCH_RENDER_DPI` | `200` | Page raster DPI |
| `FACTORY_DIRECT_OCR_LANGUAGE` | `auto` | Japanese + one Latin re-read |
| `FACTORY_READING_PLANE_WAIT_S` | `240` | Wait for a down plane before `service_unavailable` |
| `FACTORY_PAGE_TRIAGE` | `1` | One Qwen look per page |
| `FACTORY_PARTS_DRAWN_VETO` | `0` | Let the look withhold an ink split |
| `FACTORY_FAMILY_FROM_VISION` | `off` | `fill` / `on` let the look decide family |
| `FACTORY_CONDUCTOR` | `1` | E4B plan |
| `FACTORY_PART_CROPS` | on | Crop the selected part |
| `FACTORY_DOC_LANE` | `pixelrag` | Doc lane mode |
| `FACTORY_DOC_LOOP_RETRY_TEMPERATURE` | `0.2` | One re-read of a looped page (`0` = discard only) |
| `FACTORY_VECTOR_PDF` | on | Exact segments from vector PDFs |
| `FACTORY_INK_FACES`, `FACTORY_INK_HOLES`, `FACTORY_EXTENT_BINDING` | on | Ink outline, ink holes, extent binding |
| `FACTORY_HOLE_SYMBOLS` | off | Ring + cross hole symbols |
| `FACTORY_MATERIAL_REREAD` | on | Title-block zoom re-read |
| `FACTORY_VERTICAL_REREAD`, `FACTORY_CALLOUT_REREAD` | off | A/B only |
| `FACTORY_VISION_BACKEND` | `gemma` in code; deployments set `qwen9b` | Which VLM extracts — an in-process run without this set never calls Qwen |
| `FACTORY_LOCATE_UNDECLARED` | `1` | Ask for measured-but-dropped features |
| `FACTORY_BEST_OF_N` | `1` | Extra VLM proposals |
| `FACTORY_VIEW_CROPS`, `FACTORY_EUD`, `FACTORY_RAG` | off | Experimental lanes |
| `FACTORY_CAD_J_REPAIR` | `1` | Repair loop |
| `FACTORY_QA_REVERIFY` | `1` | Gemma 26B QA |
| `FACTORY_ALWAYS_EMIT` | on | Emit under review instead of refusing |
| `FACTORY_COMPILE_ENABLED` | `1` | CadQuery STEP |
| `FACTORY_TRACE` | `1` | Stage trace (one kill switch) |
| `FACTORY_ALLOW_SWITCH_OVERRIDES` | off | Allow per-job `X-Factory-Switches` |

Switches listed in `kernel/factory_kernel/switches.py` can be overridden per job for A/B runs; the job records
which config it ran under.

---

# 14. Known issues and measuring lessons

| Id | Issue | State |
|---|---|---|
| K-034 | The doc-lane reading is added at chunk 0 but the garbled OCR chunks are kept, and every number reader sees both (KS-452 ships gauges 16 and 25 against a stated 3.2). | Open — needs a measure of which reading to trust |
| K-035 | Three separate Qwen looks at one page (triage, extents, doc lane). Each is small on purpose; merging them undoes a measured win. | Open |
| K-036 | Parts count from the model is recorded, not acted on (`FACTORY_PARTS_DRAWN_VETO=0`). | Recorded |
| K-037 | Part family decided from OCR text only; the look's `shape` is recorded, not acted on. | Recorded |
| — | Hole positions on some sheets cannot be located by any lane (`detect_circles` raw count 0); they are refused, not invented. | By design |
| — | Hole angles have no measured case in the corpus. | Open |

Lessons that shape how this pipeline is measured:
- **L-018:** a verify score is not monotonic in reading quality — compare geometry when text yield differs.
- A dying tunnel looks exactly like a regression.
- The model plane is single-slot; measure serially.
- Customer STLs are often the *formed* part — score against the sheet too (`eval/sheet_truth.py`).

---

# 15. Not the live pipeline: Linear-8

[`LINEAR-8-PIPELINE-2026-09-16.md`](LINEAR-8-PIPELINE-2026-09-16.md) proposes replacing the 18 steps with
eight condition-free stages: every lane always runs and candidates are chosen by scoring; PaddleOCR and
Unlimited-OCR run together, with a fixed refinement ladder on disputed dimensions; OpenCV owns every edge and
span, OCR every number, the model every label; the VLM comes only after dimensions are settled. It is marked
**design only**. The `factory/linear8/` and `factory/drawing_pipeline/` folders currently hold no Python
sources in this checkout (only a `.venv`, test folders and `__pycache__`), so nothing above describes them.
