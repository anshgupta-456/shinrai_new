# Factory CAD — end-to-end pipeline

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
Sourced from live code · **2026-09-15** (`factory_pipeline.py`, `pipeline_a.py`, `page_triage.py`, `ir_self_consistency.py`, `undeclared_features.py`, `pixelrag_doc.py`, `factory_ocr.py`, `api/main.py`, `factory_kernel/`)

Upload a drawing → background worker reads it → kernel builds SketchIR (including every hole) → OpenSCAD puts a 3D mesh on screen.

File map of this CAD tree (every source, test, fixture, temp dump): [`FACTORY-CAD-WORKING-TREE.md`](FACTORY-CAD-WORKING-TREE.md).

**Trust law:** OCR owns printed numbers. Ink owns where things sit on the page. Models may propose topology. The kernel decides. Missing or conflicting evidence becomes `needs_clarify`, never a silent wrong solid.

**Qwen always looks.** Pipeline A produces a candidate IR; it cannot finish a job alone. There is no skip gate and no skip-score: `FACTORY_PIPELINE_A_MIN_CONF`, `skipped_vlm`, `combined_conf = min(conf, qa.score)`, `PipelineAResult.confidence`, and job metadata `pipeline_a_confidence` do not exist. Stage evidence scores (constraint-graph coverage, CAD-workspace coverage, OCR-bound share) still appear on the engineering trace. They do not decide whether the model is called. Keep-A (`_pipeline_a_grounded` / `_pipeline_a_outverifies`) fires only when the VLM does not return `ok`. A `PHOTO` classify is a label on the candidate (`dispatch_kind`), not a refuse.

**Foreground:** operator uploads, then polls every 2 s. **Background:** everything after step 3 runs in a FastAPI task on `:8420` (no queue). API restart fails in-flight jobs.

**Two axes:** `status` = lifecycle (`extracting` → `emitting` → `rendering` → `ready` / `needs_clarify` / `failed`). `readiness` = quote claim (`draft` → `review_required` → `quote_ready`). On-screen 3D is `model.stl` (OpenSCAD). Manufacturing solid is `model.step` (CadQuery). Same SketchIR.

---

# Scan all 18

This is the whole pipeline in one table. **After this table, each of the 18 is explained in full** — why the step exists, what we actually do, what runs in the background, which models (if any), how holes are handled, what the operator sees, and what happens if it fails.

| # | Step | Input | Output | Goes to |
|---|---|---|---|---|
| 1 | Operator uploads a drawing | PNG/JPG/WEBP/PDF ≤ 10 MB, JWT, `x-shinrai-product: factory` | Authenticated `POST /agent/factory/jobs` with file bytes | Core BE |
| 2 | Core BE authenticates and binds tenant | That POST | FormData + `X-Shinrai-Tenant` (from session, never the body) | Factory API `:8420 POST /jobs` |
| 3 | Factory API mints the job | File + tenant | HTTP **202**, `JobRecord` (`extracting` / `draft`), job dir on disk. Qwen9B prewarm starts in background | Frontend poll + background pipeline |
| 4 | PDF is split into page images | Source PDF or image | `{stem}-pageN.png` at 200 DPI. First page = CV / silhouette page | `run_factory_fugu_pipeline` |
| 5 | Drawing understanding — OCR owns the numbers | PDF/PNG + tenant | `ocr_text`, regions (text+bbox), `source_pages`, `cv_circle_count`. **`language=auto`** (the japan engine transliterates Latin at high confidence). Rescue 0/90/270 if empty | Page catalog |
| 6 | Page catalog — one part or many sheets | Per-page OCR + ink + **one look per page** | Scoped pages, or **per-part padded crops** + combined IR. `page_report` (with `kind_source`). Child CAD-J. Perimeter holes placed **before** the join. Joined **verify AND repair** last, and a repair may not cost a body | Mechanical understanding |
| 7 | Mechanical understanding — parts, forms, plan | `ocr_text`, page count, name | E4B plan, ①②③ catalog, cropped PNG for the selected part. The model's own `parts_drawn` is **recorded** beside the ink count, acted on by nobody (`FACTORY_PARTS_DRAWN_VETO=0`) | Doc lane or Pipeline A |
| 8 | Doc lane — Qwen markdown (PixelRAG) | PDF/pages (only if OCR sparse or A missed) | Richer `ocr_text` (markdown). A looped page gets **one re-read off greedy**. Not CAD | Pipeline A |
| 9 | Pipeline A — classify and parse the drawing | Scoped pages + OCR + regions | `DrawingParseResult`: lines, φ/W×H/t=, title, family, bend. The family is inferred from TEXT; the step-6a look's `shape` is **recorded** beside it (`FACTORY_FAMILY_FROM_VISION=off`) | Ink |
| 10 | Ink evidence — outline, scale, **and drawn holes** | Page / vector PDF + parse | Outline, `px_per_mm`, `InkHoles[]` (pixel marks → mm, Ø snapped to n-φ) | Constraint graph |
| 11 | Constraint graph → SketchIR (**holes placed**) | Graph inputs + ink holes + OCR callouts | Family SketchIR with `features[].hole` / slots / **described perimeter** from pattern and/or ink | Merge, then **always** the vision model |
| 12 | Merge, CV, verify | Merged IR + verify + parity | Merged IR + A candidate. **Every drawing then goes to Qwen** | VLM (always) |
| 13 | Vision model — topology proposal | Page images | Loose SketchIR from Qwen9B (Gemma retry if allowed). Does not own Ø. **Made self-consistent**: a target naming one possible entity is renamed; a feature it measured and dropped is asked for | Expand / cap / merge |
| 14 | Assemble — expand, cap, merge, **normalize holes** | Vision or A IR + OCR | Bounded IR: patterns expanded, runaway holes capped, OCR numbers win, holes on the plate, **each profile keeps its own t=**. A FINISHED vision read that does not verify loses to a Pipeline A read that does | Verify |
| 15 | Mechanical review — verify, CAD-J, 26B QA | Assembled IR + drawing | `VerifyReport`, repaired IR (perimeter **before** hole-count row), bilingual clarify | Emit or ask |
| 16 | CAD generation — three emitters (**holes become cuts**) | SketchIR | `model.scad`, `build.py`, `profile.dxf`, `ir.json` | Sidecars |
| 17 | Sidecars — STL/PNG and STEP | SCAD + CadQuery script | **`model.stl`** (3D on screen) + `preview.png` + **`model.step`** | Readiness |
| 18 | Readiness + frontend 3D | Files + reports + STL bytes | `quote_ready` or `review_required`. Three.js orbits the mesh | Operator |

Keep reading: the next section is the same 18, explained properly. The flowchart at the end is the same 18 in order.

---

# Each of the 18, explained

## Step 1 — Operator uploads a drawing

**Why this step exists.** Factory CAD starts only when a human hands us a sheet. The cockpit on `/factory/sketch` is not a CAD editor and it does not invent geometry. Its job is to get bytes into the product plane under a Factory session, then wait.

**What we are doing.** The operator is logged into the Factory SKU. They pick one of four sources:

1. A local file — PNG, JPG, WEBP, or PDF, at most 10 MB (`FACTORY_MAX_UPLOAD`).
2. A verified sample from `GET /samples` (handwritten-sketch corpus fixtures with known IR).
3. A corpus drawing already in eval.
4. A file already in Factory Files (`createFactoryJobFromFile` downloads the blob, then posts it as a job).

The page builds an authenticated `POST /agent/factory/jobs?filename=…` with the raw bytes as `application/octet-stream`. That POST goes to Core on `agentApiBase()` — the public API host — **not** through the Next.js rewrite. A multi-minute Factory job dies with `ECONNRESET` on that proxy; this is why Sketch uploads bypass it.

Nothing has been read yet. There is no OCR, no model, no 3D. The toolbar shows that an upload started. `createFactoryJob` will, after a 202, immediately start polling (that polling is the operator-side of step 3, not CAD work).

**Background / models.** None. This is a browser click.

**Holes.** None yet. The drawing may have `4-φ9` printed on it; we have not looked.

**What the operator sees.** File picker / sample / corpus chooser. Product chrome stays Factory. A non-factory product never reaches this route.

**If it fails.** Empty body → 400. Wrong product header later → 403 on Core. Oversize is 413 on the API (step 3). Network to Core down → the cockpit reports upload failed; no job exists.

- **Input:** drawing ≤ 10 MB, session JWT, header `x-shinrai-product: factory`.
- **Output:** authenticated `POST /agent/factory/jobs?filename=…` with file bytes.
- **Goes to:** Core BE (step 2).

---

## Step 2 — Core BE authenticates and binds tenant

**Why this step exists.** Factory API `:8420` is an internal sidecar. It must never be the public door. Core is the only place that knows who the operator is, which tenant they belong to, and that this request is Factory — not Corporate, not Education.

**What we are doing.** `BE/src/routes/factory.ts` handles `POST /factory/jobs`:

1. `requireAuth` — the JWT must be a live password session. A scoped ops token cannot mint a CAD job.
2. `requireFactoryProduct` — header `x-shinrai-product` must be `factory`, else **403**. Product is never taken from the JSON body.
3. `tenantOf(res)` — tenant id is taken from the verified session. **Never from the body, never from a query string.** That is the IDOR wall: one tenant cannot name another tenant’s id and pull their jobs.
4. Filename comes from `?filename=` (trimmed) or defaults to `sketch.png`. Empty bytes → 400.
5. Core wraps the bytes as `FormData` (`file` + original name) and `fetch`es `${FACTORY_URL}/jobs` with headers `X-Shinrai-Tenant` and `X-Shinrai-Product: factory`. Timeout is the Factory long timeout (pipeline can run up to 30 minutes; this POST itself should return in seconds because the sidecar returns 202).
6. The sidecar’s status and body are copied back to the browser.

From this point on, every GET/PATCH for this job carries the same tenant. A mismatch is **404, never 403**, so a foreign tenant cannot learn that a job id exists.

Job ids that later appear in URLs are regex-checked (`^[0-9a-f]{32}$`) so a crafted string cannot become path traversal or SSRF into the sidecar.

**Background / models.** None. This is auth + proxy.

**Holes.** None.

**What the operator sees.** Still a spinner. They never talk to `:8420` directly.

**If it fails.** 401 if the session expired (FE clears `shinrai.session` and routes to login). 403 if the product header is wrong. 502 `factory_failed` if the sidecar is down. 400 empty upload.

- **Input:** Bearer token + file bytes.
- **Output:** proxied FormData with the bound tenant.
- **Goes to:** Factory API `:8420 POST /jobs` (step 3).

---

## Step 3 — Factory API mints the job

**Why this step exists.** This is the fork. The browser is done talking. The machine starts working. If we waited here for OCR and CAD, the HTTP connection would die and the operator would think the upload failed. So we mint a job, write the file, return **202 Accepted**, and do the rest in a FastAPI `BackgroundTasks` worker.

**What we are doing** (`POST /jobs` in `factory/api/main.py`):

1. Optional `X-Factory-Switches` is parsed. Unless `FACTORY_ALLOW_SWITCH_OVERRIDES=1`, a non-empty override header is **403** — eval/A-B only, never a customer lever.
2. Mint a 32-hex uuid4. Create `FACTORY_DATA_DIR/<id>/`. Write `job.json` with `status=pending`, then the source bytes as `source_filename`.
3. If `len(content) > MAX_UPLOAD` (10 MB) → mark `failed` / `upload_too_large` → **413**. The job record still exists so the failure is inspectable.
4. Set `status=extracting`, `readiness=draft`, `tenant_id` from the header Core sent.
5. Queue **two** background tasks **before** returning:
   - `prewarm_factory_vlm()` — fire-and-forget load of **Qwen3.5-9B** on `:8009` (~10–25 s). Must never fail the upload and must never delay the 202. Qwen looks at every drawing, so extract must not wait on a cold alias.
   - `_run_upload_pipeline(job_id, tenant, product)` — the worker that owns steps 4–18. Taken under `_JOB_SEM` (concurrency cap). Wall clock `FACTORY_PIPELINE_TIMEOUT` default **1800 s**.
6. Return **HTTP 202** with the `JobRecord` JSON. The body includes `id` and `status=extracting`.

**Background (this is the start of the real pipeline).** There is **no Redis, no Celery, no queue**. The worker is process-local. If `:8420` restarts, `_fail_orphaned_jobs` marks every in-flight job `failed` with `worker_restarted_before_completion`. That is honest: the work is gone.

The frontend `waitForFactoryJob` polls `GET /agent/factory/jobs/:id` every **2 seconds** for up to **30 minutes**. Transient network errors retry (up to 8, backoff). Terminal statuses are `ready`, `failed`, `needs_clarify` — those return to Sketch so Review can open. Timeout throws `factory job timed out`.

`job.json` is written atomically (temp file + `os.replace`) so a poll mid-write cannot read a 0-byte file and 500.

**Models.** Qwen9B **prewarm only**. It does not read the drawing yet.

**Holes.** None yet.

**What the operator sees.** Pipeline dock: extracting. Job id exists. They can refresh; the job persists.

**If it fails.** 413 oversize. 403 illegal switches. Sidecar crash after 202 → poll sees `failed` / worker restarted.

- **Input:** file bytes + tenant. Optional `X-Factory-Switches`.
- **Output:** 202 + `JobRecord` + `job.json` + source on disk. Two background tasks started.
- **Goes to:** operator poll (foreground), and step 4 inside `_run_upload_pipeline`.

---

## Step 4 — PDF is split into page images

**Why this step exists.** Every later vision, OpenCV, ink-hole, silhouette, and VLM lane needs a raster. A PDF is a document, not a picture. We render it once, at a known DPI, so millimetres-per-pixel later has a stable pixel grid.

**What we are doing** (`_image_paths_for_job`):

- If the source is already PNG/JPG/WEBP, that file **is** page 1. `vision_images = [that file]`.
- If it is a PDF, each page is rendered at `FACTORY_SKETCH_RENDER_DPI` default **200** through ingest `:8209/render` (pypdfium2; we do not ship `pdftoppm` — GPL). Fallback: local pypdfium2 at `dpi/72` scale.
- Files land in the job dir as `{stem}-pageN.png`.
- Page cap `FACTORY_MAX_SKETCH_PAGES` — a 40-page FAX is not a sketch job.
- The **first page** is remembered as the CV page: Hough circle stamp (step 5) and the §6 silhouette mask (step 15) both use it unless a later crop replaces the page.

No geometry is inferred here. We are only making pictures the rest of the pipeline can measure.

**Background.** Yes — inside `_run_upload_pipeline`. Status is still `extracting`.

**Models.** None. Rasterization is deterministic.

**Holes.** The pixels of drawn holes now exist on disk, but nobody has counted them.

**What the operator sees.** Still extracting. For a 3-page PDF this is the first noticeable pause.

**If it fails.** Render sidecar down → local fallback. Unreadable PDF → job `failed`. Too many pages → cap, later `source_pages_unread` if we cannot read the rest.

- **Input:** source PDF or image in `FACTORY_DATA_DIR/<id>/`.
- **Output:** `vision_images[]` — one PNG per page. `document_path` for ingest.
- **Goes to:** `run_factory_fugu_pipeline(..., vision_images=…)` — step 5.

---

## Step 5 — Drawing understanding — OCR owns the numbers

**Why this step exists.** Every millimetre we will ever trust has to come from **print**, not from a model guessing. `4-φ9`, `2×3-φ6`, `2-6.6キリ`, `SPHC 3.2t`, `1150`, `R576` — if we do not read them here, later stages either invent them or stop. This is the authority for numbers. Ink (step 10) will own **position**. Models will never be allowed to overwrite a printed Ø.

**What we are doing** (`DRAWING_UNDERSTANDING` in `factory_pipeline.py`):

1. **The engine is asked for `auto`, not Japanese.** This matters more than anything else in this step, because it is
where the *deterministic* lane can lie. **PaddleOCR-japan does not READ Latin text — it TRANSLITERATES it into
kana/kanji lookalikes and still reports HIGH confidence**, so nothing downstream can tell a reading from a garbling.
The OCR server's own source gives the examples (`"macro avg"` → `"MaCrO コVB"`, `"0.608"` → `"ō.608"`), and on
`452-260702-100-KS-452` page 1 `5φ穴` came back `Ｓゃ穴`. An engineering drawing is the WORST page for that engine:
almost entirely digits, Ø, R, t and material codes with a little Japanese around the edges. MEASURED against the live engine 2026-09-15, one image both ways: `language=japan` returns `3.2ł` and `ł3.2`,
`language=auto` returns `3.2t` and `t3.2` — **the `t` of the gauge callout becomes `ł`**, and that number is the
extrude height, so no thickness parser matches it and the harvester falls back to some other number on the sheet.
Also MEASURED against the
server's own `prefers_latin_engine`: a typical drawing page scores `cjk_ratio 0.000` and a drawing carrying
`穴は13φ` / `曲げ` scores 0.148, both under its 0.30 ceiling — while a Japanese covering letter scores 1.000 and is
correctly left alone. `auto` runs the primary pass, then **one** upright Latin re-read only when the page reads
non-Japanese, and `pick_latin_result` discards it unless it covers the page; a deployment with no Latin model
degrades to the primary engine unchanged. `FACTORY_DIRECT_OCR_LANGUAGE` defaulted to `japan` and was set by no
deployment, so that default applied everywhere. The sidecar's own `SHINRAI_OCR_LANGUAGE` is a deployment choice
(its code default stays `ja` because Corporate and Education share it) and every bring-up script now exports `auto`.

2. **Ingest OCR.** `ingest_sketch` POSTs the full PDF (when the source is PDF) or the page PNG to ingest `:8209`. Tenant and product namespace the request so Edu⟂Corp isolation holds even at OCR. The sidecar runs **PaddleOCR-jpn** with `det_limit_side_len=2880` (default 960 zeroes dense Japanese). Return: `chunks[]` (text) and `regions[]` (text + bbox + page). We join `ocr_text` and build a page ledger: which pages actually produced characters.

3. **Direct OCR rescue (if ingest is empty).** Measured on a real customer sheet: ingest returned six chunks / five characters while the same OCR service, asked directly, returned 30 items (`1150`, `551`, `R576`, `Ø13`, `Ø10`, `3.2t`). Without rescue the job died at `source_pages_unread` and never reached the doc lane. So we call the OCR family at orientations **0 / 90 / 270** (faxes are often rotated) and, if characters appear, **enrich both the text and the boxes**. Boxes matter: without them dimension-binding, extent bands, and callout contradiction are dead, and extent falls back to “the largest two linears.”

4. **Reading-plane wait (if still empty).** Nobody-there-to-read-it is not “this drawing has no geometry.” OCR, the doc lane, and the VLM sit behind a tunnel to the GPU box. When it drops, every upload used to come back as `source_pages_unread` + `no_entities` — a verdict on the **drawing** for an outage of the **plane**. Measured: a four-page PDF that reads 306 × 50 with six holes once the tunnel is back was shown as a drawing with no geometry. So we probe `services_down()`, wait a bounded time for the plane to heal, retry ingest + rescue. If it is still down we return `service_unavailable` — retry when they are back — **not** “this sheet is blank.”

5. **Hough circle stamp.** OpenCV `detect_circles` on page 1 writes `metadata.cv_circle_count`. This is a **topology backstop** (“did the ink have circles?”), not millimetres and not a hole list. Glyph counters (circled ①②③) are **not** filtered here; step 10 drops Ø < 1 mm. The stamp flows into every later merge so a VLM that under-enumerates can be challenged.

6. **Sheet notes on a crop.** A crop of one part on a multi-part page does not contain the standing notes written once for the whole sheet (`穴は13φ`, `t3.2`, material). `_read_ocr` therefore joins the crop’s own OCR with `sheet_text` marked `[sheet notes]`. `sheet_text` is **empty for a whole page** — only a crop gets it. Without this, splitting KS-452 page 1 took Ø13 away from both plates.

7. **Ledger.** `source_pages = {expected, read, unread, complete, lane: ingest, pixelrag_deferred: true}`. Confidence of this stage = read_pages / expected_pages. PixelRAG is **deferred** on purpose — we do not spend GPU on markdown until Pipeline A misses or OCR is too sparse to try A.

While this runs, Qwen9B prewarm from step 3 is overlapping on purpose.

**This `ocr_text` is the authority for hole-related print:** `4-φ9`, `6-の9` (JA OCR of φ), `$13`, `2×3-φ6`, `2-6.6キリ`, `3-8リーマ`, `穴は13φ` / `穴は13％`, `長穴 (10×20)`, pitch, P.C.D, thickness gauges. A later VLM that “sees” φ8 against OCR φ9 **loses**.

**Background.** Yes. Status still `extracting`.

**Models.** PaddleOCR, `language=auto` — the japan engine, plus ONE Latin re-read on a page that reads non-Japanese. Not a CAD model. OpenCV Hough is classical CV, not a neural net.

**Holes.** We now **know the printed numbers** (count, Ø, キリ/リーマ, slots). We do **not** yet know where each hole sits. `cv_circle_count` is only “how many circular marks on page 1,” and it is allowed to be wrong.

**What the operator sees.** Still extracting. Trace (if enabled) records OCR chars and circle count.

**If it fails.**

- Ingest down and plane still down after wait → `service_unavailable` stub, **no CAD**.
- Multi-page with unread pages → hard `source_pages_unread`, ask operator / retry.
- Empty after rescue on a live plane → `vision_degraded`; we still do not invent text.
- Single-page unread → degraded, continue with what we have.

- **Input:** PDF or PNG + tenant + ingest URL.
- **Output:** `ocr_text`, `regions[]`, `source_pages`, ingest `payload`, `cv_circle_count`.
- **Goes to:** step 6.

---

## Step 6 — Page catalog — one part or many sheets

**Why this step exists.** A three-page PDF might be three views of **one** bracket, or three **different** parts on one RFQ. If we mash them into one extractor pass, measurements break. Measured: `easy_drawing_1` (80×80 flange on sheet 1/6 and 72×54 on sheet 6/6) came back as a fragmented solid at 51.7% error; each page alone reads exactly right. Metalman FAX 452-260702: three pages, three parts — one L was built from page 2 against the page 1 plates the operator was looking at.

**What we are doing.**

1. **Ask the model what each page is, once.** Classifying a page from its OCR text alone fails on exactly the
pages that matter: a fax whose page 1 PaddleOCR cannot read scores below `DRAWING_SCORE_MIN` and is filed as
`document`, and the record then says `drawing_pages: []` / `no_drawing_page_found` about a sheet that plainly
draws a part. `page_triage.triage_pages` shows Qwen every page image and asks for three fields and nothing else
— `{kind, parts_drawn, has_dimensions}` — the same small-question discipline as `page_extents.py`: **ask for
two numbers and you get two numbers.** A `form` that draws a dimensioned part IS a drawing (`is_a_drawing`), which
is the order-sheet-with-a-hand-drawn-part case. The verdict is **upgrade-only**: it can promote a page to
`drawing`, never demote one the text already read as a drawing, so a model that is wrong about a good page cannot
take it away. Recorded as `kind_source: text | looked`, so the ledger says which lane decided. Fail-soft to
`None` on any error; `FACTORY_PAGE_TRIAGE=0` turns it off. Verified live on `590-260625-9253-MH`: the page record
went from `kind: document` / `drawing_pages: []` / `no_drawing_page_found` to `kind: drawing`,
`kind_source: looked`, `drawing_pages: [1]`.

2. **Capture every page’s text first**, before any narrowing. Once we pick page 2 of 9, nothing downstream used to say what the other eight held, so a second drawing or a bend table on page 5 was not rejected — it was **invisible**. `build_page_report` is text-only and cheap. It rides inside `source_pages` so it reaches `ir.metadata` on every exit path (a second key on payload never did).

3. **A lone page can draw several parts.** `detect_parts_on_page` used to run only inside the multi-page branch, so a one-page sheet never split. `_document_has_several_parts` now fires when `page_count > 1` **or** a single page has ≥ 2 ink parts. The sheet’s own ①② numbering **outranks** a contour guess: if `extract_part_catalog` already found two labels, we do not rename them `page-01b`.

4. **Score pages.** `build_page_catalog` + `_page_extents`. `pages_are_one_part` asks: do these pages state the **same overall size** (views of one part) or **different overalls** (different parts)?

5. **Different parts, nothing selected** → recurse **per part, not only per page**. A page that draws two plates is cropped twice (`crop_part`). The crop is **padded** (`PART_CROP_PAD_FRAC = 0.45`) so dimension chains and `x 4` in the white around the part survive, and it **stops at the midline** between peers so the neighbour is not swallowed. Each crop is a child `_run_factory_fugu_pipeline` with `sheet_text` = that page’s full OCR. 🆕 **And each child keeps its own trace.** Children ran with `NullRecorder()` — correct at first, because a child writes the same `StageId`s into the same `{job}/trace/trace.json` and the last one would overwrite the document's — but the cost was that a multi-part job produced **no stage trace for any of its parts**, and those are exactly the jobs that go wrong. All three holes found in this branch (child never repaired · join never verified · join never repaired) were dug out of source one at a time because there was nothing recorded to read. A child now writes to `{job}/children/page-01/trace/`, named with the id `GET /parts` already shows. Raw model answers were never lost — `recording()` is opened once in the public wrapper — so what this restores is the reasoning between them.

6. **Child pages get the repair a job gets.** CAD-J (`_repair_child_page`) used to run only in API finalize, so page 2 `Z曲げ` / page 3 `L曲げ` came back as flat rects when they were children of a joined document. The child is offered the same operators, including **perimeter holes**, using **that page’s doc-lane text** (ingest on a fax misses `曲げ`; the parent already sliced `_all_page_texts`).

7. **Described holes before the join.** `_place_described_holes`: the 308 plate’s crop holds the perimeter chains; `13 φ` lives on another page. Neither exists while the other is being read. After every child returns, and **before** `combine_page_irs` (which caps text at `PAGE_TEXT_CAP` and used to truncate `25 | 258 | 2`), we place perimeter holes with the part-local chains and the **document** bore. Count is the guard — if the chains cannot produce exactly the stated number, nothing is placed.

8. **Join, lay out, verify AND REPAIR last.** `combine_page_irs` carries every page's `ocr_text` into the joined IR — the join builds fresh metadata, so before this the combined document reached the rest of the pipeline with **zero characters of text**. `PAGE_TEXT_CAP` (4000) is then shared by **`_fair_share`**, not spent first-come-first-served: truncating the concatenation let page 1's two crops consume the whole budget, and pages 2–3 — the `Z曲げ` / `L曲げ` sheets carrying the bend word, the gauge and the callouts — contributed nothing at all (`['[page 1]', '[page 1]']`). Each page now takes an even share and a page needing less donates the rest (`993 / 992 / 992 / 991`). Part ids follow the entity prefixes via `_label_parts_from_pages` + `page_part_id(page, index)` — `page-01`, `page-01b` — because built per PAGE the picker offered three entries for a four-part model and the second plate was **not selectable at all**; a page drawing several parts numbers **all** of them. `keep_all_bodies = true`. `normalize_holes_in_plate` on the combined IR (child `hole_position` used to skip this). `_verify_joined_document` runs **last** so the report judges the geometry that ships — a joined job used to arrive with `verify_report present: False`, which never meant "nothing wrong", only that nobody looked. Child reports cannot stand in: `_repair_child_page` reforms the child after its own verify and `normalize_holes_in_plate` moves the holes again after the join, so every one of them is stale by the time the document exists, in both directions. No re-projection: there is no single page to project four parts onto, and `reprojection: None` already means "never projected". 🆕 **And the report is now acted on.** Verifying a join without repairing it left the joined IR as the ONE
geometry here that could be told exactly what was wrong with it and never offered an operator that fixes it —
`repair_unbuildable_geometry` is reached from Mechanical Review and from `finalize_verified`, and a join returns
through neither. **Ninth recorded instance of an operator that is registered and cannot be reached.** MEASURED
2026-09-15, and every code is one the loop already answers: `182-260302-NAM` shipped **0.0 and no solid** on
`path_geometry_invalid` — one arc claiming R5 across a 40 mm chord — while `arc_to_chord`, written for exactly that
and gated on exactly that code, sat unreached; `452-KS-452` shipped 0.0 carrying `dimension_mismatch`,
`feature_count_underfit` and `bend_geometry`, whose answers are `dimension_match`, `perimeter_holes` and
`bend_l_profile`. `_repair_joined_document` offers them, and **a repair may not cost a body** — the one rule a join
needs and a single part never does. Every operator was written for ONE part, so turned loose on four laid out side by
side the cheapest way to answer a complaint about part three is to stop having part three, and
`repair_verifies_better` would approve because the score goes up. The body count is therefore checked directly and a
repair that reduces it is refused however well it verifies, the same reasoning that stops `_keep_the_better_read`
swapping a joined document for one child's plate. The document's own metadata (`keep_all_bodies`, `pages_modelled`,
the per-page `ocr_text`, the page report) is carried across the repair, which works on geometry and knows none of it.

9. **Different parts, a page/part is locked** (`selected_part_id` or `/select-part`) → narrow OCR, regions, and `vision_images` to **that page only**. Critically, `ocr_path` becomes the **page PNG**, not the whole PDF. Leaving it on the document used to let the doc lane re-read the whole file and silently undo the split (`easy_drawing_1` came back `(no rect)` + `multi_part_drawing`).

10. **Same part, multiple views** → keep all pages together. Later view-fusion / bend evidence can use them.

Fail-soft: an unreadable page is skipped, not crashed. Autoselect of a page is recorded (`page_autoselected`) so quote_ready cannot pretend the operator chose.

**Background.** Yes. No extra HTTP. Child recursions are in-process.

**Models.** One cheap Qwen look per page for the triage (three fields, fail-soft, upgrade-only). The catalog arithmetic itself is deterministic. Child recursions always send that page through Qwen.

**Holes.** Hole callouts on **unselected** pages must not leak into the selected part. Combined IRs keep each part’s holes on **that** body. Perimeter patterns stated in words are placed here, before the join, not by crossing two chains into a grid (`chain_grid` / `test_two_chains_crossed_are_not_two_chains_read.py`).

**What the operator sees.** Later: `GET /parts` (every modelled body, labelled), page report, `pages_modelled` note. They can `POST select-part` (full re-extract from step 4) or `POST split` (one child job per ①).

**If it fails.** Unreadable page → skip. No extents → conservative “treat as one” or autoselect the richest page. A child that cannot be repaired is still modelled.

- **Input:** per-page OCR, optional extents, optional `selected_part_id`, page PNGs.
- **Output:** scoped `ocr_text` / regions / images, or a combined IR with `keep_all_bodies`; `page_report`; `page_catalog`; `verify_report` on the join.
- **Goes to:** step 7, or straight to parse/finalize when the join already returned a combined IR.

---

## Step 7 — Mechanical understanding — parts, forms, plan

**Why this step exists.** We know what was **printed**. We still do not know what **kind of job** this is: a drawable plate, a shaft, an L, a hopper, a multi-① sheet, or a sheet that *looks* like an order form. An order form is not a stop. Handwritten geometry on a 注文書 still has to reach Pipeline A and Qwen. Running CAD on letterhead-only text may underfit; that is a later verify/clarify, not a no-3D exit here.

**What we are doing** (`MECHANICAL_UNDERSTANDING`):

1. **Document context.** Harvest material, `t=` / `3.2t`, quantity, part name, finish.

2. **E4B conductor** (`plan_factory_extraction`). **Qwopus / E4B on `:8004`**, ~12 s JSON, `FACTORY_CONDUCTOR` default on. Returns `{worker, complexity, part_family, max_vision_pages}`. It does **not** see the image — only OCR text, page count, filename. Down or garbage → heuristics from keywords (`plate` / `shaft` / `bracket`) and page count. That plan later **caps how many pages a VLM may see** so a 12-page FAX cannot dump twelve images into Qwen.

3. **Part catalog.** `extract_part_catalog` finds ①②③ (and similar) labels in text.

4. **Multi-part without a selection.** We used to return **no geometry** and ask the operator to choose between parts they had not been shown. Standing rule: always produce a model and name what is wrong. So we locate parts on the page (next item) and read the **largest located** part — the sheet’s primary subject — with `multi_part_autoselected` so it cannot become `quote_ready` until a human confirms. First-in-catalog is marker order, not size: on `complex_drawing_2` it picked a 100 mm bracket over the 500×480 panel the sheet is about.

5. **Part crop** (`FACTORY_PART_CROPS` ON). `locate_catalog_on_page` uses markers + ink + OCR bboxes. When a part is selected (or autoselected), **crop the PNG** and **shift every OCR bbox into crop coordinates**. Every later hole / ink / VLM / silhouette lane reads **this crop**. Uncropped, part ②’s `4-φ9` leaks into part ①. Labels that cannot be located are **not** treated as parts — stray numbering used to report six “parts” none of which was the panel. If nothing is placeable, we read the **whole sheet** and say the labels were seen but not found.

6. **Invalid selection.** `select_part_text` empty → `invalid_part_selection`, do not silently read a neighbour.

7. 🆕 **The model already counted the parts, and nothing used the number.** The crop is made BEFORE the vision
model reads the part, and that ordering is deliberate and measured: uncropped, part ②'s `4-φ9` leaks into part ①, and
KS-452's unpadded crops read `272 × 200`, which was a guess. Every later lane — ink, the n-φ parser, the VLM, the
silhouette — has to see one part's callouts and nobody else's. But it makes a wrong split **unrecoverable**: after the
crop the model never sees the whole sheet again, so it can never say *"that was one part"* or *"you cut my part in
half"*. Meanwhile `page_triage` (step 6, which runs BEFORE this) already asks every page for `parts_drawn` and the
pipeline used only the `kind` field. That number is now recorded — per page as `page_report.pages[].parts_drawn`, and
as `source_pages.parts_disagreement` whenever it differs from the ink count — and acted on by **nobody**:
`FACTORY_PARTS_DRAWN_VETO` defaults to **0**. Off because the corpus does not yet justify it (eleven drawings, eighteen
pages, exactly ONE splits, so ink false-positives are rare) and because turning it on risks undoing a measured win —
KS-452 went from three flat rectangles to four parts on the strength of that split. When it IS on the veto is
**downward only**: it can withhold a split the ink proposed, never create one, so a model counting three where the ink
found one changes nothing. No opinion (a failed look, `FACTORY_PAGE_TRIAGE=0`) never vetoes.

**Background.** Yes. E4B is a short JSON call, overlapping remaining extract.

**Models.** E4B/Qwopus `:8004` — **plan only**, not CAD.

**Holes.** Cropping is load-bearing for holes: the ink lane and n-φ parser must see **this part’s** callouts and marks, not the whole FAX.

**What the operator sees.** Later: part chips, “modelled the largest ① — confirm or select another.” `GET /parts`, `POST select-part` re-enters at step 4, `POST split` mints one child job per ①.

**If it fails.** Conductor down → heuristics. Invalid part id → 422 on the select API. An order-looking sheet continues to step 8 / 9.

- **Input:** `ocr_text`, page count, filename, optional `selected_part_id`, page PNG + regions.
- **Output:** `FactoryExtractionPlan`, `part_catalog[]` with bboxes, cropped PNG + shifted regions.
- **Goes to:** step 8 if OCR is sparse / A later misses; else step 9.

---

## Step 8 — Doc lane — PixelRAG / Unlimited-OCR

**Why this step exists.** PaddleOCR is the first text source, not always a complete one. Flange drawings often OCR φ as の and collapse PCD / `t=` callouts. A キリ or 長穴 the first pass missed still has to reach step 11. This lane recovers **markdown text**. It does not place holes and it is not CAD.

**When it runs.** **Skipped** on a clean Paddle read. It runs when:

- Ingest OCR is sparse or noisy (before the first Pipeline A attempt — do not wait for a false-high A miss when the disk evidence is already thin).
- Pipeline A underfit and we need richer text before / while Qwen looks.
- `FACTORY_PIPELINE_MODE` is not `pipeline_a` (legacy full doc path).

**What we are doing.** Default `FACTORY_DOC_LANE=pixelrag`:

1. **Unlimited-OCR 3B** (MoE, on-prem) produces a baseline markdown of the page/PDF — **when it is deployed at all.**
   This deployment turns it OFF by pointing `FACTORY_UNLIMITED_OCR_URL` at `http://127.0.0.1:1`, an unroutable
   loopback port, so in practice the lane is **Qwen-only**. `if not URL` does not catch that spelling, so every page
   used to dial a service that cannot answer and appear in the trace as a document lane that was consulted;
   `_document_lane_url` now short-circuits it with **no network call**.
2. **Qwen3.5-9B on `:8009`** fuses per-page into richer markdown (PixelRAG).
3. Fallbacks: qwen9b-only → unlimited-ocr-only if one side is down.
4. **Loop guard, and ONE re-read off greedy.** A lane that repeats itself has stopped reading. Measured: 7098-TN, a
   `Top Section / Bottom Section` block five times over became a staircase outline the drawing does not have. If
   `doc_text_looped`, we **discard** the markdown, keep ingest OCR (poorer and honest), and note `doc_lane_looped`.
   🆕 Discarding was the whole answer, and it is expensive: MEASURED 2026-09-15 that left tn7098 reaching every
   downstream reader with **187 characters**. The page is read GREEDILY on purpose — t=0.05 once made a single sheet
   come back as a bullet list and as a markdown table, 1,129 vs 44,059 characters, with the deterministic readers
   resolving different plate sizes from each — but **degenerate repetition is exactly what greedy decoding does when
   it sticks**, so re-asking at t=0 returns the same loop by construction. A looped page therefore gets ONE re-read at
   `FACTORY_DOC_LOOP_RETRY_TEMPERATURE` (0.2; `0` restores discard-and-continue). Narrow on purpose: one page, one
   retry, only after a loop, and if the retry also loops the older discard stands exactly as before. The greedy
   default is untouched for every page that reads cleanly, which is the measurement that put it there.
5. Complex PDFs cap `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12`.
6. Enrich payload: replace/extend `ocr_text`, restamp CV circles, update `source_pages.lane`.

**Background.** Yes. This is often the longest GPU wait besides VLM extract.

**Models.** Qwen3.5-9B (+ Unlimited-OCR 3B where deployed — off here). Not genius (26B). Not CadQuery.

**Holes.** Can recover a missed `キリ` / `リーマ` / `長穴` / PCD so step 11 can parse callouts. Still **no coordinates**. A looped doc lane that invented a staircase is exactly why we discard fiction rather than “enrich.”

**What the operator sees.** Job metadata `doc_lane`, `doc_pages`, `doc_chars`. Soft note if looped.

**If it fails.** Fail-soft: keep ingest OCR. Empty markdown → continue to Pipeline A with what we have.

- **Input:** PDF or page PNGs (`ocr_path` already scoped to the chosen page/crop).
- **Output:** richer `ocr_text`; `doc_lane` / `doc_pages` / `doc_chars` on the job.
- **Goes to:** step 9.

---

## Step 9 — Pipeline A — classify and parse the drawing

**Why this step exists.** Default `FACTORY_PIPELINE_MODE=pipeline_a`. The doctrine is: **deterministic drawing parse first, then the vision model always looks**. Pipeline A is a candidate, not a finish. Classify labels the input; it does not refuse a photo.

**What we are doing.** No VLM extraction yet — but the step 6a look's `shape` answer is available here, recorded beside the text's own classification.

**Classify** (first): `PHOTO` / `VECTOR_PDF` / `SCANNED_DRAWING` / `UNKNOWN`. The label is recorded (`dispatch_kind`). A phone photo of a part still continues — we parse, ink, and let Qwen propose whatever it understands. A weak read becomes verify/clarify later, not a no-3D exit here. A vector PDF keeps exact segments for the ink lane. A scan goes to the raster ink path.

**Engineering parser** (deterministic, `engineering_parser/`):

- Line density, view frames, title-block box.
- Dimensions from OCR: φ, W×H, `t=`, chains, radii, angles.
- Title block: material, part number, rev, scale.
- Part family: plate, disk, shaft, L-profile, hopper, tray. 🆕 **And a look is asked the same question, because this
one is a judgement about SHAPE made without seeing the shape.** `classify_part_family(ocr_text)` decides the family
from OCR STRINGS alone — on text that arrives as `ł3.2` when the JA engine transliterates a gauge callout (MEASURED
against the live engine, step 5). It is load-bearing: Pipeline A branches on it, so a shaft becomes a **revolve** and
a plate an **extrude**, and getting it wrong does not blur a number, it builds the wrong KIND of solid. The scar is
already in the code — *"Disk/flange before shaft: concentric φ drawings used to become shafts or bends."*
  `page_triage` (step 6a, which runs BEFORE this) now carries a `shape` field on the call it already makes, asked in
  the vocabulary of what is DRAWN (`flat_plate` / `disk` / `shaft` / `bent_sheet` / `l_bracket` / `box_or_tray` /
  `other`) rather than in this taxonomy, so the model reasons about the picture and the translation stays ours.
  `other` maps to nothing, never to a guess.
  **It is recorded and, by default, acted on by nobody.** `_family_with_vision` writes every disagreement to
  `source_pages.family_disagreement` on every run; `FACTORY_FAMILY_FROM_VISION` decides what may happen:
  `off` (default) text always wins · `fill` a look may answer ONLY where the text says `UNKNOWN`, supplying an answer
  and never overruling one · `on` a look wins any disagreement. `UNKNOWN` is not rare on the drawings that matter —
  it is reached when almost no dimensions parse, which is exactly the garbled-fax case.
  🔑 **Why this question and not the ink lane's.** A shaft LOOKS like a shaft: identity is what a model is good
  for. Position is not — on this stack a model's own bbox scored **IoU≈0** against known positions, which is why
  step 10 owns coordinates and the TRUST law says the VLM never draws a bbox. Vision answers what something IS;
  deterministic code answers where it is and whether it is right.
- Bend spec if forming evidence exists.
- Optional title-block OCR zoom (`FACTORY_MATERIAL_REREAD` ON) so `SPHC 3.2t` is not missed.
- Vertical reread and callout reread default **OFF** (A/B switches; not the customer default).

This step **reads** hole-related numbers into `parse.dimensions`. It does **not** decide where each hole sits. Placement is steps 10–11.

**Background.** Yes. CPU-heavy OpenCV + parsing. Status still `extracting`.

**Models.** None for classify/parse. Title-block zoom is still OCR, not Qwen.

**Holes.** Callout strings are now structured dimensions (count, Ø, kind). Positions are still unknown.

**What the operator sees.** Nothing extra at this step.

**If it fails.** UNKNOWN with thin evidence → a weak A candidate; Qwen still looks. Parser errors are fail-soft notes. A PHOTO label does not stop the job.

- **Input:** scoped pages, `ocr_text`, regions, optional vector PDF page 0.
- **Output:** `DrawingParseResult` (family, dims, title, views, bend).
- **Goes to:** step 10.

---

## Step 10 — Ink evidence — outline, scale, and drawn holes

**Why this step exists.** A number without a position is not evidence. A pixel circle without **mm per pixel** cannot become a millimetre hole. Pipeline A used to place holes only from text (count, pitch, offset, P.C.D). On most real sheets the positions are **drawn, not tabulated**, so the plate came out with `hole_pattern_unresolved` and **no holes**. This lane is how drawn holes become millimetres.

**What we are doing.** Three jobs, in order: outline, scale, holes.

**Outline** (first hit wins):

1. Vector PDF segments — exact geometry when the file is vector.
2. Thick-line face — the JIS heavy ink that encloses the part (`ink_faces`). Otsu-after-blur used to keep 1-px dimension lines as “thick”; the filter is line **weight**, not any dark pixel.
3. Contour OpenCV — last resort.

The outline polygon is written as the **§6 silhouette sidecar**. Later verify compares the solid’s shadow to this mask (advisory, not a silent resize).

**Scale.** Dimension lines + extension lines → `ink_span` and `px_per_mm` (`dimension_binding`). Width/height come from the outline’s dimension **bands**, then from dimension **lines** (`ink_span`, evidence rank 5) with mm/px. The 991×911 guess is impossible by construction: we do not pick the two largest numbers on the sheet. A side view sharing an axis can supply extrude depth; a `t=` that disagrees is a **soft** clarify, not a cube (`Height: 340` is not thickness).

**Then holes from the ink** (this is where holes are *found on the paper*):

1. Circular voids **inside the thick-line face** (best when the face sealed).
2. Else **hole symbols** — drawn ring + centre cross. `FACTORY_HOLE_SYMBOLS` default **OFF**. On some scans Hough returns 0 or ~1800 phantoms while the mark finds the real count.
3. Else **Hough `detect_circles`**.

The face is **not** a gate: if there is no sealed face, we still place from symbols/Hough inside the outline **centreline box**. Otherwise those drawings lost every hole silently.

**Then pixels become millimetre holes** (`holes_from_ink` in `ink_holes.py`):

| Rule | What it does |
|---|---|
| No scale | No holes + note `no_scale`. **Never guess mm.** |
| Centre | Must sit in the outline centreline box; y flipped (image y-down → kernel y-up) |
| Ø formula | `(2 × radius_px + stroke_px) / px_per_mm` — inner edge plus one stroke to the drawn centreline |
| Drop | Outside frame, radius < 2 px, Ø < **1 mm** — glyph counters and dots are not holes |
| Diameter | If printed callout Ø agrees within **15%**, **OCR owns the diameter** (`diameter_source: ocr_callout`). Ink still owns **position** (`source: cv`, rank 4) |
| Count | Callout count is compared; mismatch is a **note**, never a silent pick of ink-or-text |

No neural net on this step.

**Background.** Yes. OpenCV on the (possibly cropped) page PNG.

**Models.** None.

**Holes.** This is the first time we have **(x, y, Ø) in millimetres** from the drawing. They are still `InkHoles.features[]`, not yet SketchIR `features[].hole`. If the sheet’s text later **solves** a pattern (step 11), those solved centres win and ink is only a check.

**What the operator sees.** Later: ink notes (`no_scale`, `no_ink_holes`, `diameter_snapped_to_callout=N`, `h3:too_small`). Outline reseat notes if the mask was rebuilt.

**If it fails.** No outline → weak extent, later clarify. No scale → holes stay empty (honest). Face failed → still try Hough inside the box.

- **Input:** page PNG and/or vector page, `parse.dimensions`, `ocr_text`.
- **Output:** `ExtentBinding`, outline sidecar, `px_per_mm`, `InkHoles` (features + notes).
- **Goes to:** step 11.

---

## Step 11 — Constraint graph → SketchIR (holes placed)

**Why this step exists.** Ink found marks. OCR found numbers. We still need a **solid description** — family, extrude, bends, and a hole list the emitters can cut. That description is SketchIR (JSON). Holes live in `features[]`, never as a second extrude body.

**What we are doing.**

**From text, in parallel with ink**, `hole_pattern.py` parses `ocr_text`:

| Callout | Example | Meaning |
|---|---|---|
| Counted φ | `4-φ9`, `6-の9`, `$13` | N holes of that Ø (JA OCR φ alphabet) |
| Grid | `2×3-φ6` | 2×3 pattern Ø6 — **not** a 2×3 plate. Substring `60` must not bind to `660`. |
| Drill / ream | `2-6.6キリ`, `3-8リーマ` | Counted holes **without φ**. Ø must be 0.5–50 mm or we refuse (`3〜66キリ` is not a 66 mm cut) |
| Stated bore | `穴は13φ`, `穴は13％` (OCR of φ), `5φ穴` | The holes **are** that size even without `n-`. `％` joins only here — measured as direct-OCR damage to a handwritten ring |
| Stated bore, **translated** | `**Hole:** 13 φ`, `Hole: φ13` | `_STATED_HOLE_EN`. The doc lane TRANSLATES, and a reader knowing only the drawing's spelling goes blind exactly when the drawing's own text is too damaged to read: on KS-452 page 1 PaddleOCR renders `5φ穴` as `Ｓゃ穴`, so this line was the **only** surviving statement of the size and 18 holes shipped at Ø7. The ring stays required and `％` does **not** cross — a typed label carries no OCR damage, and `Hole: 13%` would otherwise read as a bore |
| Prose count | `12 holes arranged in a …`, `Hole Pattern (6 holes)` | `stated_hole_count_in_words` — REPORTS (`holes_described_not_placed`), never builds. Kept out of `_expected_feature_count`, which feeds `_repair_hole_count` and would lay that many holes in a row. `φ5穴` is a **diameter**, not a count of five |
| Slot | `長穴 (10×20)`, `2-長穴 10×20` | Obround. Circles will never find this |
| Perimeter (words) | `12 holes … rectangular perimeter`, `Top row: 3 holes`, `Corners are not occupied` | `perimeter_holes.py`: chains that **sum to a side** (`74\|80\|80\|74` → 308) locate stations. Count is the guard — if the product is not exactly the stated N, **nothing is placed**. CAD-J runs this **before** `hole_count` (which would lay a row). |
| Pattern extras | pitch X/Y, offset, centred, **P.C.D**, start angle | Enough to **solve centres** without ink |

`expected_hole_count` is derived from those callouts (`feature_cap.py`). Drawn ink count is an input, not a silent override.

**Constraint graph** (`constraint_graph.py`): nodes = linear / diameter / thickness. Edges = pitch, offset, equal Ø. Missing pitch → worklist (`hole_pattern_unresolved`), not a crash. `always_emit` ON continues under review instead of empty IR.

**`ir_from_constraints`** builds the first solid description (still JSON):

- **Family:** plate, disk, L-profile, hopper, tray, shaft — from parser + graph, not from “many Ø ⇒ shaft” (panel drawings list hole diameters).
- **Ops:** extrude / `sheet_bend` / revolve (`add` or `cut`). Bend **without forming evidence** is flattened back to plate (a flat sheet is not bent because someone OCR’d a K-factor table).
- **Holes** in `features[]`:
  - If the text pattern **solves** (`solve_hole_centers`: pitch grid, centred row, PCD bolt circle) → those millimetre centres **win**; ink is a check.
  - Else ink features from step 10 are attached as `features[].hole`.
  - Slots from 長穴 become **slot** features (width × length), not circles.
- Graph completeness, extent evidence rank, and hole-placement source are recorded on the engineering trace. They are not a skip-score and they do not skip step 13.

Glyph counters as holes were a known closed bug: they are already dropped in step 10; if any remain, they still fail Ø < 1 mm / off-outline later.

**Background.** Yes. Pure kernel, no GPU.

**Models.** None.

**Holes.** This is the first SketchIR hole list. Pattern-solved **or** ink-attached. Slots included. Count is now something verify can compare to `n-φ`.

**What the operator sees.** Nothing yet. IR is in memory / trace.

**If it fails.** Unsolved pattern + no ink → features empty + clarify, still may emit a plate under review. Shaft mis-class from hole Øs is guarded by plate keywords.

- **Input:** `ocr_text`, family, ink holes, extent binding, gauge / title.
- **Output:** SketchIR dict (`entities`, `ops`, `features[]`).
- **Goes to:** merge, then the vision model (always).

---

## Step 12 — Merge, CV, verify

**Why this step exists.** Join OCR numbers onto the constraint IR, run live CV / bolt repair, and verify Pipeline A's candidate. This step does **not** decide whether Qwen is called. **Every drawing goes to step 13.**

**What we are doing.**

**Merge** (`merge.py`) first:

- OCR overwrites conflicting numbers (invariant: OCR owns print).
- W×H is oriented by the **drawn** entity (`_orient_extent_pair`) — no 660×495 transposition.
- Gauge `SPHC 3.2t` is thickness; outline “Height: 340” is not. That was the **cube bug**: OCR `Height: 340` became `t=340` → solid block on SPHC hoppers. `harvest_sheet_thickness` / `sanitize_plate_extrude` prefer gauges and reject outline dims.

**Live CV + bolt/PCD.** OpenCV topology × OCR mm. `repair_disk_bolts_from_ocr` for flange bolt circles. This **same function** runs on the A path **and** the VLM path so one route cannot skip bolts.

**Verify + drawing parity** (deterministic, not 26B):

- `verify.py` — topology, thickness, hole count vs callouts, holes off plate, Ø vs material.
- `qa_drawing_parity` — does the IR’s stated W/H/t/hole count match what OCR said, within tolerance?

**Background.** Yes.

**Models.** None here. Qwen always runs in step 13.

**Holes.** Bolt/PCD repair can add missing flange holes from OCR. Merge can snap Ø. Hole-count vs `n-φ` still fails verify when the IR is a 2-hole plate against `6-φ9`.

**What the operator sees.** Trace records verify/parity scores. A's IR is retained as a candidate. Keep-A (`_pipeline_a_grounded` / `_pipeline_a_outverifies`) currently fires only when the VLM does not return `ok`.

- **Input:** constraint IR + ingest payload + page PNG.
- **Output:** the merged/verified IR plus the A candidate.
- **Goes to:** step 13.

---

## Step 13 — Vision model — topology proposal

**Why this step exists.** Every drawing is looked at. Pipeline A is a candidate, not a finish. Some sheets have no solvable pattern, weak ink, missing scale, or a family A cannot name; the model may still **propose** “this is a plate with a bolt circle.” It does **not** own millimetres.

**What we are doing.**

1. Pick geometry pages: conductor `max_vision_pages` + context window. View crops default **OFF**.
2. Warm **Qwen3.5-9B** on `:8009` (cold is OK; prewarm from step 3 usually already hit). Probe 26B only — Factory **never cold-starts genius**. Genius is required warm for QA; extract fallback is separate.
3. **Qwen9B extract.** JSON under `response_format json_schema` with **bounded arrays**. That is what stops an open-ended hole list (the 152-hole runaway starts here if unbounded). Prompt teaches SketchIR v2: paths, add/cut tree, patterns as **one** feature (`2×3-φ` / `bolt_circle`), not 6 invented circles. The model may say “bolt circle” or “6 holes”; Ø still comes from OCR at merge.
4. Grammar recorded: `enforced` / `refused` / `ignored` + `schema_violations` — so “the schema held” is a fact in the trace, not a hope.
5. **An answer is made to agree with itself, before anything reads it.** `dangling_targets` reads the model's own
`dimensions[]` and `ops[]` back and reports every id it referenced and never declared. MEASURED 2026-09-15 over 40
stored extractions: **29 of them do this.** It is TWO faults that need opposite answers.
   * A **NAMING slip** — `596-BIN` and `182-NAM` returned `{"target": "plate.t"}` with their only entity called
     something else. The shape exists, the number exists, only the name is wrong, so `ir_self_consistency` renames it
     **when exactly one declared entity could carry that attribute** (`.w`/`.h` → one rect; `.t` → the one profile an
     extrude builds from). Two candidates and it is left alone: a guess would put one part's width on another. It
     also no longer costs a re-sample — the retry predicate (`residual_dangling`) judges the answer as it will be
     USED, not as it arrived.
   * A **feature the model measured and dropped** — `225-KS` returned a 270 × 240 plate, four `extrude/cut` ops
     against `h1`..`h4`, five dimensions measuring them (including `radius 9 → h1`), the `hole_position` clarify the
     skill asks for, and `features: []`. The part shipped as an unbroken plate. Nothing can COMPUTE those centres —
     not the OCR, not the ink (`detect_circles` `raw_count: 0` on that fax), not the model's own answer — so
     `undeclared_features` **asks** for them: the same size of question `page_extents` proved, on an image the model
     has already read, for ids it has already committed to. Guards, because a located hole is a cut in steel: only
     ids the answer itself referenced (it can never introduce a feature), the first pass's diameter **wins** (it
     locates, it does not re-size), a centre must fall strictly inside the outline, and each feature stands alone —
     unlike a perimeter pattern, these are independent measurements, so three located holes plus an honest
     `feature_count_underfit` for the fourth beats an unbroken plate. `FACTORY_LOCATE_UNDECLARED=0` turns it off.
   Two different things are easily confused here, so keep them apart: the verifier's `dimension_target_missing` is
   narrower **on purpose**, restricted to `<id>.w` / `<id>.h` (an outline measured and not built), because orphaned
   HOLE targets are ordinary and `feature_count_underfit` already reports them. A bare `h1` never reaches that code.
   `vision/skills/cad_extraction.md` **OUTPUT DISCIPLINE rule 5** also tells the model to read its dimensions back
   before finishing — *model it or drop the dimension* — and the mini-examples say they own their ids (`ha1` was
   being copied out of the example into real readings). 🔴 That rule alone was measurably **not enough**: with it
   live in the image, `596-BIN` still returned one dangling target, `225-KS` five, `tn7098` eight. Prompt-side
   instruction does not close this; the two answers above are what does.

6. Best-of-N (`sample_best_of_n`) default **N=1** (OFF). If on: N−1 more proposals at distinct seed offsets, each expanded + capped like the first; §6 silhouette picks; `never_worse_than_first` asserted.
7. Optional RAG = past jobs as **reference**, never as measurements.
8. EUD 4-pass default **OFF**.
9. If Qwen failed **and** genius fallback is allowed **and** 26B is already warm → retry with **Gemma 4 26B**. On the H200 factory-vlm path, genius fallback is **forbidden** so Qwen cannot silently ride the 26B (VRAM / SKU split).

Features from this step carry `source: vlm`, `status: proposed`.

**Background.** Yes. This is the other long GPU wait. Status still `extracting`.

**Models.** Qwen3.5-9B required. Gemma 4 26B only as warm retry when allowed. E4B is not used here.

**Holes.** The model may emit a **pattern** (one feature) or a loose list. It must not invent Ø. Unbounded lists are the 152-hole failure mode — schema + step 14 cap exist because of it. Inner circles the model drew as outline are not holes yet (step 14 bore).

**What the operator sees.** Later metadata: worker, grammar, best_of_n.

**If it fails.** Empty/invalid JSON → keep A IR if any. Both fail → `vision_degraded` / `no_entities`. Timeout counts against the 1800 s budget.

- **Input:** page (and optional crop) images; conductor page cap; schema.
- **Output:** loose SketchIR, features `source: vlm`.
- **Goes to:** step 14.

---

## Step 14 — Assemble — expand, cap, merge, normalize holes

**Why this step exists.** A and VLM paths **rejoin**. Raw VLM JSON is not emittable: patterns are still one feature, hole lists can run away, named holes may be missing from `features[]`, a centre circle may be a body instead of a bore, centres may sit on a false midline. This is the **hole-cleanup spine**.

**What we are doing, in order:**

1. **Expand patterns.** A VLM `2×3-φ6` / `bolt_circle` is still one feature. `expand_pattern_features` (`hole_pattern.py`) turns it into concrete holes **before** the cap. Pipeline A already placed from evidence, so it is **not** expanded this way (double expansion would duplicate).

2. **Feature cap** (`feature_cap.py`). Drop duplicates, holes outside the outline, overrun vs `n-φ` / キリ. The **152-hole runaway becomes 5** when the callout says 5. Hard clarify on overrun. **Pipeline A IR is not capped** — A’s holes came from evidence; capping them would throw away ink. Also: the hole must still fit the plate **after** merge (Ø38 on a plate that later shrinks is re-checked).

3. **Fill holes the model named.** If the VLM dimensioned holes it never put in `features[]`, create them. Diameter from the **page that named them**, not concatenated whole-FAX text (substring `60` binding to `660` was a closed bug).

4. **Merge again.** OCR numbers still win. Orientation / gauge laws from step 12 re-applied so a VLM cannot resurrect the cube.

5. **Inner circle → bore.** A `CircleEntity` inside the extrude profile that no op names is a **through-hole**, not a second body. Measured: Ø12 centre bore shipped as a flat patch because emitters only cut `features[].hole`.

6. **Normalize on the plate** (`normalize_holes_in_plate`). Centres into plate/disk frame; linear rows redistributed off a false midline; pitch-as-coordinate reconciled (30 mm pitch is not X=30); `holes_off_plate` counted; soft `hole_position` notes.

7. **Sheet laws.** Dimension-chain vs claimed W/H — contradiction = **hard clarify**, not a silent resize that throws holes off the outline. R-callout → corner arc (symmetric). Drop disjoint extra bodies. Prefer ink outline over a wrong model path. `_apply_thickness_to_extrude` binds a `profile.t` to **that** profile only; a joined sheet of 3.2 / 10 / 3.2 must not `max()` to t=10 on every extrude. Only ADD extrudes take thickness; a v2 **cut** must not reset to **add**.

**Evidence rank** from here through resolve:

operator 6 › ocr_callout = vlm = ink_span 5 › ocr_positioned = cv 4 › constraint_graph 3 › unstamped 2 › magnitude guess 1.

A worse VLM must not replace a better A read.

**Background.** Yes. Pure kernel.

**Models.** None (we are cleaning what a model already proposed, or A’s IR).

**Holes.** After this step the hole list is the one verify and emitters will see: expanded, capped, OCR-Ø, on-plate, bores included, slots still slots.

**What the operator sees.** Cap / overrun / hole_position / outline_reseated notes in clarify.

**If it fails.** Cap hard-clarify still allows emit-under-review if entities exist. Chain contradiction blocks silent resize.

- **Input:** vision or A IR + OCR + payload + outline.
- **Output:** assembled SketchIR.
- **Goes to:** step 15.

---

**Keeping the better read.** `_pipeline_a_grounded` and `_pipeline_a_outverifies` sit behind `if not vision_result.ok`; they cannot fire while vision is working. A model that does not FAIL but reads BADLY can still replace a better A reading: MEASURED 2026-09-12 on `162-260701-940-BIN`, an 80 × 150 plate with two 長穴 located by the sheet's own `25 | 100 | 25` chain, verifying at 1.0, handed to a model that saw no features, shipped as an unbroken plate. `596-260702-3147-BIN` fell 1.0 → 0.3 the first time the model always looked.

So the assembled read is compared with Pipeline A's before it is finalized. **Both sides are FINISHED here**, which is the only reason this can be asked: `_pipeline_a_outverifies` judges against the VLM's RAW read, and its comment records the cost of that — the raw route still has CV holes, slot fit and bolt repair to come, so comparing finished against unfinished took 074-NAM from 0.9 to 0.0 and NGN from 1.0 to 0.2. The rule stays the narrow one, **clean not merely better**: a clean assembled read is never replaced, whatever the scores; Pipeline A wins only when the model's finished read does not verify and its own does. Kept reads are stamped `kept_pipeline_a_over_vision`.

---

## Step 15 — Mechanical review — verify, CAD-J, 26B QA

**Why this step exists.** Assembled IR is still a **proposal**. Before we spend OpenSCAD/CadQuery, we check it against the sheet’s own laws, repair what is mechanically obvious, and let genius **look** (never edit). `operator_confirmed` does **not** soften these gates — confirmation is audit intent, not a quote unlock.

**What we are doing.**

**Verify** (`verify.py`) hard gates that specifically care about holes:

- Modelled count vs `n-φ` / キリ / 長穴 / `expected_hole_count`. One of the three sources feeding that expectation is
  the READER'S OWN dimensions (`_dimensioned_but_unmodelled`): a target naming a feature it never emitted is a feature
  it saw and skipped. 🆕 It counted **dimensions**, not features — so `225-KS`'s `linear 180 → h1` plus
  `radius 9 → h1`, which is simply the normal way to describe a bore (a position AND a size), read as two holes and
  the operator was told "~5 holes" about a sheet whose reader had seen four. That number is not cosmetic: it is what
  `feature_count_underfit` reports and what the repair gate then goes looking for, so an inflated count sends the loop
  hunting a hole nobody drew. Counted per distinct MISSING root now — a pitch naming one modelled hole and one that is
  not (`h1,h9`) is evidence of exactly one.
- `holes_off_plate` — a hole whose centre is outside the material.
- Hole Ø larger than the stock it is cut in, or Ø so small vs thickness it is a scale error (punching wants Ø ≳ t; a 19:1 depth-to-diameter “hole” is not a hole).
- Plus: topology, thickness vs W/H, bend honesty (flat sheet not bent without evidence), path geometry (`path_geometry_invalid` = **fail-closed**, no emit).
- Degraded vision + a single disk → likely a **hole diameter standing in for the part outline** — review, do not generate.
- Soft `holes_described_not_placed` — the sheet describes a pattern in **words** (`12 holes … Top row: 3`) that could not be placed. It reports and does not build: a count with no positions is something to TELL the operator, never something to cut. Suppressed when the hard `feature_count_underfit` already owns the message.

Unknown clarify codes are **HARD** (fail-closed). Standing notes (measured R, reseated outline, unread slot, dropped bend, **`holes_placed_from_description`**) **survive a clean run** so they are not dropped off `quote_ready`. Measured: 596-260702 outline rebuilt to fit stated height, `outline_reseated_note` on the IR, job shipped `quote_ready` with an **empty** worklist until standing notes were kept.

**CAD-J repair** (`cad_j_repair.py`) loops ≤ **3**. Operators, in order: impossible arc→chord, outline vs stated extent, self-crossing rebuild, bend→L, dimension match, **`perimeter_holes` (before `hole_count`)**, then hole-count row. Perimeter is asked first because a chain-located 12-hole frame is better evidence than twelve holes in a line. A repair is kept when `repair_verifies_better`: not only `after.score > before.score`, but also when it **retired** a hard issue and introduced nothing it did not declare. Silhouette vs ink mask is **advisory**. Child pages of a joined document get this same loop (`_repair_child_page`) — API finalize used to be the only caller.

**A stated pattern is not a verify failure.** `_repair_perimeter_holes` is offered on its **own terms** — whenever the sheet states a pattern this part has not got — rather than as an answer to a complaint, because `_expected_feature_count` reads `n-φd` callouts and is deliberately blind to a count written in prose: a page whose holes exist only in its description expects none, cannot underfit, and verifies clean with one hole. Gated behind `feature_count_underfit` the operator resolved all twelve when called directly and the pipeline never once asked it. `repair_verifies_better` still decides, so a clean part can only stay clean or improve. The bare count still does **not** open the repair gate: admitting it lets `hole_count` answer the same complaint with an evenly-spaced midline row — measured twice, a drawing honestly reporting "4 called out, 1 modelled" became four holes at invented positions reading `verify_ok: True`, caught both times by `test_pipeline_characterization`. The pattern is placed because the drawing says **where**; a bare count never will be.

**Gemma 4 26B QA** (`qa_reverify` on `:8003`): looks at the drawing + spec + OCR (up to 4 page images). Lists mismatches only (hole-count disagreement, a disk standing in for a hole, missing slot). It **never rewrites geometry**. Fail-soft: timeout/empty → **no mismatches** (a flaky QA cannot block a good part). Complex PDFs use a task plan first. Genius must already be warm; Factory never cold-starts it.

**API emit-or-ask** (`_finalize_job_from_ir_inplace`, also used after extraction):

- **Always emit, never claim** (founder, 2026-09-05): if entities exist and not `blocks_geometry` → **emit under review**. The operator must **see holes** to correct them. Readiness (not status) carries honesty.
- Else `needs_clarify` (+ optional draft STL via `_try_clarify_preview` so Review is not a blank viewport).
- Outage codes → `failed`.
- Clean promote only if verify ok **and** no clarify at all — then status can go toward ready after emit.

HITL “Validate every element” can force emit as long as geometry is emittable; un-emittable still blocks.

**Background.** Yes. 26B QA is GPU. Verify/CAD-J are CPU.

**Models.** Gemma 4 26B — **looks only**. No Qwen here.

**Holes.** This is the last chance to refuse a wrong hole list before cuts are compiled. Count, off-plate, Ø vs material, disk-as-outline.

**What the operator sees.** Review panel: bilingual clarify, verify report, standing notes. Draft tint STL if we emitted under review or previewed.

**If it fails.** `needs_clarify` with or without draft STL. `failed` on outage / invalid path. CAD-J exhaustion leaves issues on the report.

- **Input:** assembled IR + `ocr_text` + outline sidecar + up to 4 page images.
- **Output:** `VerifyReport`, repaired IR, `clarify[]`, emit-or-ask branch.
- **Goes to:** step 16, or the Review panel (Generate design re-enters here).

---

## Step 16 — CAD generation — three emitters (holes become cuts)

**Why this step exists.** SketchIR is still JSON. Manufacturing and the on-screen mesh need **programs**. No LLM. Same SketchIR must produce the same bytes every time.

**What we are doing.** Status → `emitting`.

1. **`resolve()`** applies evidence rank onto an ephemeral `ResolvedModel`. Hole features become numeric centres and Ø. Gauge sanitizes extrude (not outline height). Operator-stamped dims (from Review edits) outrank machine provenance.

2. **`plan_ops()`** splits base / adds / cuts. `UnsupportedOp` is **fail-closed** — we never silently drop a hole cut.

3. **Three programs from the same resolved model:**

   | Emitter | File | What holes become |
   |---|---|---|
   | OpenSCAD | `model.scad` | `difference()` of cylinders / slot hulls at hole centres through the plate |
   | CadQuery | `build.py` | B-Rep hole/slot cuts; AP242 prelude |
   | DXF | `profile.dxf` | `HOLES` layer (and slot outlines); bend-allowance flat pattern |

4. **Syntax-check before any sidecar.** OpenSCAD parse + Python `ast.parse` (`compile_verify`). Invalid SCAD → `scad_compile_failed`. Invalid CadQuery → `cadquery_compile_failed`. Either → `failed`, **no 3D**. We do not send garbage to `:8421`.

5. Write `ir.json`, JA/EN spec text, tolerance table. `job.scad` / `job.cadquery` stored on the record. `dxf_available = true` once the file exists (download still gated on readiness in the UI).

**Background.** Yes. Deterministic emit on `:8420`.

**Models.** None.

**Holes.** For the first time they are **boolean cuts** in a CAD language. If a hole was missing from `features[]`, it will not appear in the mesh. That is why steps 10–14 exist.

**What the operator sees.** Status `emitting` then quickly `rendering`. Spec panel updates from IR.

**If it fails.** `scad_compile_failed` / `cadquery_compile_failed` → `failed`. Unsupported hole op → fail-closed, no silent drop.

- **Input:** validated SketchIR.
- **Output:** `model.scad`, `build.py`, `profile.dxf`, `ir.json`, spec/tolerance.
- **Goes to:** step 17.

---

## Step 17 — Sidecars — STL/PNG and STEP

**Why this step exists.** The operator orbits a **mesh**. The shop wants a **B-Rep**. Those are two different programs, two different ports, same SketchIR. Status → `rendering`.

**What we are doing.**

**OpenSCAD `:8421`.** `POST /render {scad, include_stl: true}` → `xvfb-run openscad` → `preview.png` (800×600) + **`model.stl`**. Copied into the tenant job dir. Timeout 120 s. Local fallback `_render_scad_local` if the sidecar is down. **This STL is the 3D rendered model** the operator orbits. Holes are mesh voids (triangle approximation), not manufacturing B-Rep. No neural net.

**CadQuery `:8422`.** Gated by `FACTORY_COMPILE_ENABLED` (default on). `POST /compile` executes `build.py` → **STEP AP242** (fail-soft fallback AP214) with the same holes as B-Rep, plus bounds/volume written to `geometry_metrics`. Sidecar DXF **wins** if present (unfold / allowance). Timeout 180 s.

Optional TRELLIS / mesh-preview GLB (`_try_mesh_preview`) is fail-soft and **never blocks** quote or STL.

**Background.** Yes. Two HTTP sidecars. Still no queue.

**Models.** None. OpenSCAD and OCCT/CadQuery are CAD kernels.

**Holes.** STL: visible pits/through-holes in the viewport. STEP: precise cylinders/slots for CAM. If OpenSCAD succeeds and CadQuery fails, the operator can still **see** the part; `quote_ready` will not fire (needs all four artifacts).

**What the operator sees.** Preview PNG in the dock; then the viewport loads STL (step 18).

**If it fails.** Render timeout/error → no STL, later `emit_empty` / not quote_ready. Compile fail → no STEP, same. Neither failure invents a placeholder cube.

- **Input:** `.scad` and `build.py` (+ DXF for compile).
- **Output:** `model.stl`, `preview.png`, `model.step`, `geometry_metrics`.
- **Goes to:** step 18.

---

## Step 18 — Readiness + frontend 3D

**Why this step exists.** Files on disk are not a quote. The operator needs (1) an honest **readiness** claim and (2) a **viewport** that shows the holes they must check. Manufacturing downloads must not appear on a draft.

**What we are doing.**

**Readiness is server-derived** (`_set_readiness`), never a client toggle:

- `status=ready` but no STL → downgrade to `needs_clarify` + `emit_empty`. We do not show a fake “ready” empty viewport.
- **`quote_ready` only if all of:** `status=ready`, verify clean, no hard clarify / review notes, **and all four** of `model.scad` + `model.stl` + `model.step` + `profile.dxf`.
- `review_required` if we emitted under review, autoselected a ①, standing notes remain, or verify is dirty.
- `operator_confirmed` does **not** unlock `quote_ready` by itself.

**Frontend.** Poll sees a terminal status (`ready` / `needs_clarify` / `failed`). `FactoryCadViewport` fetches `GET /agent/factory/jobs/:id/stl` (tenant-bound through Core, same 404-on-mismatch wall) and Three.js `STLLoader` orbits iso / top / front / right. Draft tint is allowed on some clarify jobs so holes can be corrected against a **real** solid — never a placeholder plate.

**If `needs_clarify`:** Review panel edits SketchIR (spec stays in sync; prefer labeled dims over collapsed entity sizes). **Generate design** `PATCH /ir` with stale `verify_report` **stripped** (a silent no-op on a stale failed report was a closed bug). That **restarts at step 15/16** — full re-verify including hole gates, then new SCAD/STL/STEP. Copilot `POST /instruct` is a **deterministic IR patch**, not a chat model. Selecting a different ① `POST select-part` **restarts at step 4**.

STEP/DXF buttons only when `quote_ready`. `?case=` patches the RFQ case; cases store only a `job_id`, never a second CAD.

**Background.** Polling is foreground. Readiness math ran at the end of the worker.

**Models.** None for the viewport. Instruct/Generate are kernel + re-verify, not a new extract.

**Holes.** The operator’s check: count the pits on the mesh against `n-φ` on the sheet. Edit Ø/centres in Review → Generate → new cuts. Until they confirm the right ①, readiness stays review.

**What the operator sees.** Orbiting STL with holes; spec; clarify worklist; maybe manufacturing downloads; pipeline dock idle.

**If it fails.** Failed job: errors in the dock, no mesh (or last draft). Timeout: poll throws after 30 min; job may still finish — refresh. Foreign tenant: 404 on `/stl`.

- **Input:** files on disk + reports + STL bytes + session.
- **Output:** on-screen 3D with holes; spec; clarify worklist; maybe STEP/DXF downloads.
- **Goes to:** the operator. Next actions: Generate (→15), select ① (→4), or send via RFQ/moat.

---

# Decision flowchart

Start at the top. Each box is the next of the 18. Diamonds are yes/no.

```mermaid
flowchart TD
  START([START]) --> S1[1. Upload drawing on /factory/sketch]
  S1 --> S2[2. Core BE: auth + bind tenant]
  S2 --> S3[3. API mints job, returns 202, prewarms Qwen9B]
  S3 --> S4[4. Rasterize PDF to page PNGs]
  S4 --> S5[5. PaddleOCR + rescue + circle stamp]
  S5 --> S5T[6a. One Qwen look per page: kind, parts_drawn, has_dimensions, shape]
  S5T --> S6[6. Page catalog: one part or many · page_report + kind_source]
  S6 --> D0{Several parts on the document or on one page?}
  D0 -->|yes, nothing selected| JOIN[6b. Padded crops · child CAD-J · described holes · join · verify AND repair last]
  JOIN --> S15
  D0 -->|locked page / one part| S7[7. Conductor + ① catalog + part crop]
  S7 --> D2{OCR sparse?}
  D2 -->|yes| S8[8. Doc lane: Unlimited-OCR + Qwen markdown]
  D2 -->|no| S9
  S8 --> S9[9. Classify + engineering parser]
  S9 --> S10[10. Ink: outline, mm/px, find holes, pixels to mm]
  S10 --> S11[11. Parse n-φ / キリ / 長穴 · graph · place holes in SketchIR]
  S11 --> S12[12. Merge OCR · CV/bolts · verify]
  S12 --> S13[13. Warm Qwen9B · extract · every drawing]
  S13 --> S14[14. Expand patterns · cap holes · fill named · bore · normalize]
  S14 --> S15[15. Verify hole count / off-plate · CAD-J · 26B QA]
  S15 --> D5{entities exist AND not blocks_geometry?}
  D5 -->|no| STOP3([STOP: needs_clarify · optional draft STL])
  D5 -->|yes| S16[16. resolve + emit SCAD / CadQuery / DXF · holes as cuts]
  S16 --> S17[17. OpenSCAD STL + PNG · CadQuery STEP]
  S17 --> S18[18. Readiness · frontend orbits model.stl]
  S18 --> END([END: operator sees 3D with holes])
  STOP3 --> PATCH[Generate design: PATCH /ir]
  PATCH --> S15
```

Walk it in order: 1 → 2 → 3 → … → 18. Branch only at a diamond. A multi-part join **returns a combined IR** and re-enters at **15** (verified AND repaired already — steps 7–14 ran inside each child, because 6b is a RECURSION, not a step). Note the left branch needs **both** several parts and no selection: a locked part sends a multi-part sheet down the right-hand route with that page cropped. Hole work lives inside **5, 6, 10, 11, 12, 14, 15, 16**. The 3D on screen is **17**. Editing dimensions re-enters at **15**, not at upload. Selecting a different ① re-enters at **4**.
