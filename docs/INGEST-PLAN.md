# INGEST-PLAN.md — P4·6 build plan (the doc-ingest sidecar = the bbox TRUST spine)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10
> Source: 3-reader verified investigation (internal-rag spine · liteparse · shinrai seams) + the
> consolidated constraint sheet — judged against DESIGN-V2-SYNTHESIS §1.2/§6.1/§6.2/§3.1/§3.2-step-6 (BINDING).
> This is the layer that makes every citation traceable to a highlighted rectangle. Build exactly to this.

## The architecture (CHOSEN — per §1.2 HYBRID, verbatim)
**LiteParse 2.0.7 text+bbox+screenshot spine · ODL 2.4.7 tables lane · PaddleOCR-jpn OCR engine behind
LiteParse's `ocr_server_url` HTTP seam (OCR_API_SPEC.md) · internal-rag persistence/chunker/guards lift.**
A FastAPI sidecar at **:8209**: `POST /ingest` (multipart `file` + `tenant_id` + `product`, fail-closed) →
`{source_kind, chunks[].{index,content,char_start,char_end,page_start,page_end}, tables[], regions[], assets[]}`.
The response is **byte-compatible + ADDITIVE only** (D3): `chunks[].{index,content}` + `source_kind` never change
shape; tables/regions/assets/bbox/page-spans are additive keys. The sidecar **NEVER embeds, NEVER writes the
brain, NEVER egresses** (D1) — Node owns bge-m3 embedding + ns-gated brain writes (P4·7). Ingest is
**DATA/READ class**: it mints NO `ApprovalActionKind`; the frozen 10-member union does not widen (D8, invariant #2).
`tenant_id`/`product` on the sidecar = defense-in-depth ONLY; Node owns the namespace (D2) — but the sidecar
still REJECTS (422) when either is absent/unknown (guards.py, fail-closed per §3.1).

> 🟢 **2026-07-10 DOCUMENT-FIRST EVOLUTION (Stages 1–3, additive) — full record: docs/DOCUMENT-RAG-EVOLUTION-PLAN.md.**
> The sidecar is no longer PDF-centric. **Stage 1 — native router** (`parser_router.py` + `parsers/`): `.docx`→python-docx,
> `.xlsx`→openpyxl, `.csv`/`.md`→native, and **PDF · images · pptx · plain-text · unknown → LiteParse (fallback, verbatim)** —
> office formats skip the LibreOffice→PDF→OCR funnel (structure + JA text survive); fail-closed on a malformed office file
> (`GuardRejection(422)`, never a silent fallback). **Stage 2 — deterministic section tree** (`sections.py`, NO LLM): parsers
> emit a `Section` hierarchy (docx heading styles · md ATX `#` · xlsx sheets) with a `section_path` trail (`" › "`-joined);
> `/ingest` tags each chunk with `section_id`/`section_path` and returns an additive top-level `sections[]`. A Section has
> **no bbox** — prose scoping, never a rectangle (TRUST law). **Stage 3 — structure-aware chunking** (`chunker.chunk_sections`
> ON TOP of an untouched `chunk_parsed`): chunk WITHIN a heading section (never cross a heading, overlap resets per section),
> never split a table; **no structure → delegate to `chunk_parsed` VERBATIM**, so the PDF/OCR/plain-text lanes are byte-for-byte
> unchanged. The `/ingest` response stays byte-compatible + ADDITIVE (frozen `source_kind` + `chunks[].{index,content}`; new keys
> = `section_id`/`section_path` per chunk + `sections[]`). Gate: `uv run pytest` **542 passed** (Stage 1–3 tests included).

**Coordinate law (§6.1, the silent-breakage class):** canonical = **PDF points (1/72"), TOP-LEFT origin,
`[x0,y0,x1,y1]`, displayed-page (rotation/cropbox-applied) space** — exactly what `events/protocol.ts:69-94`
`AnswerCitation.bbox` carries. **`coords.py` is THE single conversion module**: ODL flips bottom-left→top-left
there; Paddle pixel boxes scale ×(72/dpi) there; nothing else converts. EVERY parser ships a **render-verified
golden overlay fixture test** (render page via pypdfium2, draw the boxes, assert against a checked-in golden).
TRUST LAW: deterministic extractors own ALL coordinates; the VLM never draws boxes (D4).

**Mac-dev vs WS-runtime split (binding for every step below):**
- **Mac gate (every step, runs in CI/pre-commit):** pure-python pytest — chunker/coords/guards unit tests,
  adapter tests against **checked-in golden fixtures + mock engines** (recorded ODL JSON, mock OCR_API_SPEC
  server, born-digital PDFs). LiteParse 2.0.7 + pypdfium2 are pip-installable on macOS → the text lane and
  overlay fixtures run REAL on the Mac. PaddleOCR + JRE do NOT run on the Mac — those adapters get
  spec-level tests (contract shape, coords conversion, fail-soft, timeout) with mocks.
- **WS gate (docker, real engines):** the docker image build + real ODL JVM + real PaddleOCR-jpn + the
  **JA char-bigram recall eval ≥0.907** (B4) — this is the gate that blesses the spine for P4·7. Steps 6/7/10
  name it explicitly. Fixtures travel by file path (`curl -F`), NEVER hand-transcribed base64 (C7).

**Rejected alternatives (don't revisit without cause):**
- **pypdf as the primary text lane** (G0 doctrine): SUPERSEDED by §1.2 — LiteParse is the spine. Do NOT build
  both lanes; pypdf is not a dependency of this sidecar. If the WS JA eval gate (step 10) FAILS, the fallback
  decision goes to the founder — do not silently re-add pypdf.
- **PyMuPDF/fitz for crops & embedded images** (AGPL, A6) / **pdftoppm** (GPL, A7) / **Ghostscript** (AGPL, A8):
  banned. pypdfium2 owns ALL rasterization/crops. svg/eps/ps/ai uploads fail with LiteParse's clear error
  (DECISIONS #2 accepted). internal-rag's `pymupdf_images.py` vector-chart detection = **descoped for v1**.
- **Bundled-Tesseract LiteParse path** (A11): downloads traineddata at first use = egress violation.
  `ocr_server_url` is ALWAYS set to our local PaddleOCR server; built-in OCR never engaged.
- **26B/VLM as the OCR engine** (B7): disqualified for bulk OCR (CoT-trap, 80–214s/page, content=0). VLM is
  reserved for optional figure/chart semantic reading later — and even then never draws boxes.
- **Embedding/brain-write/rerank inside the sidecar**: D1/D9 — rerank stays a Node post-step
  (`rerank:8221 {query,passages[],top_n?}→{results:[{index,score}]}`); embed stays Node-side bge-m3.
- **MinerU / google-genai / any cloud OCR** (A9/A10): banned permanently; lift Protocols/prompts only.
- **An ingest-progress SSE frame**: not in this step. No ingest frame exists in the protocol union
  (verified, `protocol.ts:115-337` full scan); if ever needed it is a NEW additive member — defer to P4·8 FE.

## Verified seams (live evidence — trust these file:line refs)
- **Output contract target:** `projects/shinrai/events/protocol.ts:69-94` `AnswerCitation` —
  chunk_id/chunk_index/page_start/end/char_start/end/evidence_type `"chunk"|"table"`/table_index?/bbox?;
  bbox is **nullable, never gates a citation** (:64-67); carried by `agent_sources` (:247-252). Every spine
  field below must make these derivable.
- **BE ns doctrine to mirror in Python:** `BE/src/lib/product.ts:16-65` (header-only, default-DENY,
  InvalidProductError) · `BE/src/routes/files.ts:18-23` (6-pt pattern, 404-as-separation) ·
  `BE/src/db/shinraiDb.ts:44-111` (ns-locked handle, composite PK, bound-first predicates).
- **Future BE→sidecar client convention:** `BE/src/lib/agentRuntime.ts:95-109, 288-320` — env-resolved
  fail-closed target (the P4·7 client will be `SHINRAI_INGEST_URL`, missing → throw), AbortController,
  ProtocolError on non-OK. (BE client itself is P4·7 scope, not this plan.)
- **Chunker (lift-verbatim):** `~/Desktop/IDEABOX/RAG/internal-rag/backend/app/infrastructure/document_processing/chunker.py`
  (202 lines, stdlib-only) — `chunk_parsed(parsed, max_chars=1000, overlap=200)`; exact char-offset tracking
  through strip/split (`_strip_with_offsets` :112, `_split_sentences_with_offsets` :146); JA sentence regex
  `(?<=[。．!?！?])\s*` (:10); page-span mapping over `kind=='page'` segments (:75-82). Overlap chunks: content
  carries the prev tail but char_start/char_end/`primary_content` point at the CUR span only (:63-73) —
  embed `content`, display/cite `primary_content` (internal-rag migration 0010 docstring = the design doc).
- **Guards source:** internal-rag `parsers.py:47-54` (20MB / 200MB / 5000 members / 5000 pages),
  `:72-98` (pre-expand zip inspection + page cap), `:152-168` (NUL scrub — Postgres TEXT rejects 0x00).
- **LiteParse facts (verified in research/liteparse):** Python API `parser.py:64-200` — `parse()` →
  `ParseResult.pages[].text_items[]` with x/y/w/h **already top-left PDF points, Y-down** (`types.rs:18`);
  `screenshot()` pixels = points×dpi/72 (`pdfium/src/page.rs:122-125`), **NO pixel cap exists upstream**
  (grep-verified) — the cap is OURS (C1). OCR HTTP seam = `OCR_API_SPEC.md` (POST /ocr multipart file+language,
  → `{results:[{text, bbox:[x1,y1,x2,y2] pixels top-left, confidence, polygon? TL→TR→BR→BL}]}`). Per-page OCR
  trigger: text<20 chars OR coverage<0.15 OR has_images OR garbled (`ocr_merge.rs:21-58`). Office/image funnel
  via LibreOffice (120s, throwaway profile, `conversion.rs:415-478`) + ImageMagick (60s). `.txt/.md` rejected
  by screenshot (text formats have no pages). License = Apache-2.0 (LICENSE file governs; pyproject "MIT" is
  cosmetic — A12). Pin `liteparse==2.0.7` by pyproject/PyPI version, never assert on stale `__version__`.
- **ODL adapter source:** internal-rag `opendataloader.py` — element walk → StructuredTable/LayoutRegion,
  bbox convention `[left,bottom,right,top]` **bottom-left origin** (:49-56 — MUST flip in coords.py);
  upstream spawn is timeoutless (NOT acceptable — C2 hardened spawn is ours). Pin `==2.4.7` (license gate C1:
  the `>=0.5.0` range straddles the MPL→Apache switch; 2.4.7 JAR audited clean).
- **Moat untouched:** `moat/hmac/agentApprovals.types.ts:16-26` — zero ingest/document kinds in the frozen
  union; `agents/shinrai/tools/` = exactly 10 mint tools. This plan adds NOTHING there.
- **Test conventions:** no pytest exists in projects/shinrai yet (this sidecar introduces it); BE gates chain
  via `BE/package.json "test"`. Python packaging doctrine = `agents/hermes/pyproject.toml` (uv in-tree .venv,
  `requires-python >=3.11,<3.14`, EVERY dep exact-pinned `==X.Y.Z` — supply-chain rule).

## Build steps (ordered; each ends green + committed + `git push origin main` → both remotes)

1. **Scaffolding + pinned deps + license manifest.**
   Create `projects/shinrai/ingest/` exactly per §3.1: `server.py · chunker.py · guards.py · coords.py ·
   types.py · interfaces.py · adapters/{liteparse_text.py, odl_tables.py, paddleocr_jpn.py} · eval/ · tests/ ·
   Dockerfile · pyproject.toml` (+ `requirements.txt` lock export). pyproject mirrors hermes doctrine:
   uv-managed in-tree `.venv`, `>=3.11,<3.14`, exact pins: `fastapi==`, `uvicorn==`, `python-multipart==`,
   `liteparse==2.0.7`, `opendataloader-pdf==2.4.7`, `pypdfium2==`, `pillow==`, `pytest==`, `httpx==`
   (resolve latest-current versions at implementation time — verify `liteparse==2.0.7` exists ON PYPI before
   pinning; checkout-only evidence so far). PaddleOCR pins (`paddleocr==2.10.0`, `paddlepaddle==3.3.1`) live
   in a SEPARATE `adapters/ocr-server/requirements.txt` (different image lane, step 7).
   Write `ingest/THIRD-PARTY-LICENSES.md` per A3/A5: Apache-2.0 (LiteParse — record the A12 pyproject-MIT
   note, ODL+PDFBox+Jackson+OkHttp+commons-cli, PaddleOCR, python-multipart, bge-reranker ref) · MPL-2.0
   (veraPDF-gf, Rhino, Saxon) · CDDL-1.1 (JAXB, Jakarta-Activation) · BouncyCastle · MIT/BSD (openpyxl,
   python-docx, pypdf-N/A-dropped) — and the A4 rule: re-run `unzip -l` + license scan on EVERY ODL bump.
   Add `ingest/tests/test_banned_deps.py`: AST/grep over `ingest/` asserting **no** `fitz|pymupdf`,
   `pdftoppm|poppler`, ghostscript, `pytesseract|tesseract`, `google.generativeai|genai`, `smtplib`, and no
   import of embedding/DB-write libs (D1 enforcement).
   **Gate (Mac):** `uv sync` clean · `uv run pytest tests/test_banned_deps.py` green · manifest committed.

2. **`types.py` + `interfaces.py` + `chunker.py` — the lift.**
   `types.py`: port internal-rag's `ParsedDocument/TextSegment/StructuredTable/LayoutRegion/DocumentAsset`
   dataclasses + our additive response models; ALL bbox fields documented as canonical top-left PDF points.
   `interfaces.py`: `OcrProvider` / `LayoutParser` / `TextParser` Protocols (D7 — seams injected, never
   imported concretely by server.py). `chunker.py`: **byte-faithful lift** of internal-rag's chunker with a
   provenance header comment (`# Lifted verbatim from IDEABOX internal-rag
   backend/app/infrastructure/document_processing/chunker.py @ <commit/date> — DO NOT DIVERGE; MIT-internal,
   zero deps`); keep `token_count` but comment that it is a CHAR count (known internal-rag misnomer).
   Port internal-rag's chunker behaviors into `tests/test_chunker.py`: JA sentence split (。．！？),
   paragraph→sentence→hard-window ladder, exact char_start/char_end survival through strip, page-span mapping,
   overlap-chunk primary_content semantics.
   **Gate (Mac):** `uv run pytest tests/test_chunker.py` green incl. a JA fixture paragraph.

3. **`coords.py` — THE single conversion module + the golden-overlay harness.**
   Three functions, nothing else converts anywhere in the tree:
   `odl_to_canonical(bbox, page_height)` ([l,b,r,t] bottom-left → [x0,y0,x1,y1] top-left),
   `pixels_to_points(bbox, dpi)` (×72/dpi, for OCR boxes coming back through LiteParse OR raw Paddle output),
   `points_to_pixels(bbox, dpi)` (for crop/overlay rendering). Plus `clamp_to_page(bbox, w, h)` and a
   strict validator (x0<x1, y0<y1, finite, non-negative → else raise; callers fail-soft per lane policy).
   Build `tests/overlay.py`: render a fixture page via **pypdfium2** at known dpi, draw given boxes (PIL),
   write PNG, compare against a checked-in golden (hash or pixel-diff ≤ tolerance). This harness is the
   §6.1-mandated "render-verified golden overlay fixture test" — steps 5/6/7 each MUST add one.
   **Gate (Mac):** coords unit tests green (incl. round-trip identity + the ODL-flip on a rotated-page
   fixture) · the overlay harness produces a stable golden for a hand-placed box.

4. **`guards.py` — fail-closed edge + the OPEN-HIGH pixel-cap fix.**
   (a) ns guard mirroring `product.ts`: `require_ns(form)` — `tenant_id` non-empty string + `product` ∈
   `{"corporate","education"}` exactly; anything else → 422 reject BEFORE the file is touched (default-DENY;
   defense-in-depth per D2). (b) internal-rag lifts verbatim: 20MB upload cap (413), zip pre-expand
   inspection (200MB decompressed / 5000 members), 5000-page cap, NUL scrub (C6). (c) **THE HIGH FIX (C1):**
   `pixel_budget_ok(page_w_pt, page_h_pt, dpi)` — reject/downscale when `w*h*(dpi/72)² > BUDGET`
   (budget a module constant, ~50 MPix/page); cap `dpi` (≤300) and `max_pages` before any
   LiteParse `parse()/screenshot()` or pypdfium2 render; set `PIL.Image.MAX_IMAGE_PIXELS` explicitly at
   module import. Every rasterization call site in this tree goes through this guard — grep-test enforces it.
   (d) svg/eps/ps/ai → immediate 415 with a clear bilingual error (A8/DECISIONS #2), never reaching LiteParse.
   **Gate (Mac):** `tests/test_guards.py` — oversize upload 413 · zip-bomb fixture rejected pre-expand ·
   NUL scrubbed · missing/array/unknown tenant/product → 422 · **DoS fixture: a huge-MediaBox PDF
   (e.g. 2000×2000pt page @ dpi 300) is REJECTED before render** · svg → 415. On green: update AGENTS.md §5 —
   the pixel-cap finding moves OPEN→CLOSED (cite this step).

5. **`adapters/liteparse_text.py` — the primary text+bbox+screenshot lane.**
   Wrap `LiteParse(ocr_enabled=True, ocr_server_url=<env SHINRAI_OCR_URL>, ocr_language="ja", dpi=150,
   max_pages=<guard cap>, preserve_very_small_text=False)` — `ocr_server_url` ALWAYS set (A11: built-in
   Tesseract never engaged; missing env + a scan that needs OCR → fail-closed 503-style error, not silent
   degraded text). The SYNC native `parse()` runs in `run_in_threadpool` (C3). Build `ParsedDocument` with
   per-page `TextSegment(kind='page')` (page boundaries from `ParseResult.pages` — this is what gives chunks
   their page spans), TextItems pass through UNCONVERTED (already canonical top-left points — assert via
   coords validator only). Per-page screenshot capability via `screenshot(page_numbers=…)` behind the pixel
   guard. Office/image inputs ride LiteParse's LO/IM funnel (containers get the binaries in step 8; on the
   Mac these paths are mock-tested only). Density bookkeeping: record chars/page per page in `parser_meta`
   (the ~150 chars/page B3 number is the analytics threshold; the live OCR trigger is LiteParse's own
   per-page gate — do not double-gate).
   **Gate (Mac, real LiteParse):** born-digital JA+EN fixture PDFs → chunks carry correct char+page spans;
   a `search_items`-located phrase's merged bbox passes the **golden overlay fixture** (step 3 harness);
   `.txt/.md` parse fine and screenshot is cleanly refused. **WS gate marker:** the JA recall eval for this
   lane is step 10 — until step 10 is green this lane is NOT blessed as the spine (B6).

6. **`adapters/odl_tables.py` — the tables lane (hardened, fail-soft, default off).**
   Per D5: `OdlTableParser(LayoutParser).extract_tables(pdf_bytes) -> list[StructuredTable]` — lazy-import
   `opendataloader_pdf`, tempdir → `convert(format=["json"])`, port internal-rag's `_walk_recursive` /
   `_extract_table_rows` / `_cells_from_nodes` / `_rows_to_markdown` near-verbatim (provenance comment).
   **Hardened spawn (C2):** the JVM must be a DIRECT child with `timeout=` (the ODL JVM hang lesson) — if the
   wheel's `convert()` hides the spawn, invoke the JAR via our own `subprocess.run([...], timeout=120)`
   wrapper instead (JAR shipped UNMODIFIED, subprocess-only — A2). Broad `try/except → []` fail-soft (NOT
   raise — a table-lane failure must never kill text ingest). EVERY emitted bbox goes through
   `coords.odl_to_canonical` (the ONE flip). Gate behind `layout_mode: off|odl`, **default off** (regression-
   safe). Also `_append_table_section` markdown into the searchable text (internal-rag pattern) so chunks can
   cite tables.
   **Gate (Mac, mock):** recorded ODL JSON fixture → StructuredTables with FLIPPED canonical bboxes proven by
   a golden overlay fixture (boxes drawn on the rendered page LAND on the table); engine-raises → `[]` +
   ingest still 200; timeout path unit-tested with a stub child. **WS gate (docker):** real JRE
   (`default-jre-headless`) run on the fixture corpus reproduces the mock JSON shape; JVM-hang drill
   (SIGSTOP the child) → timeout fires, request completes table-less.

7. **`adapters/paddleocr_jpn.py` — the OCR_API_SPEC server (ONE server, two consumers).**
   A separate small FastAPI app (own Dockerfile lane, CPU-only) implementing `OCR_API_SPEC.md` **verbatim**:
   `POST /ocr` multipart (`file` image + `language` ISO 639-1 "ja") → `{results:[{text, bbox:[x1,y1,x2,y2]
   pixels top-left, confidence, polygon}]}` — forward Paddle `rec_polys` as the 4-pt polygon (rotated/vertical
   JA recovery, D6). Engine: `paddleocr==2.10.0` + `paddlepaddle==3.3.1`, **`det_limit_side_len=2880`** (B1 —
   default 960 near-zeroes dense JP: 0.058 vs 0.883). Start from `research/liteparse/ocr/paddleocr` reference,
   adapt. This ONE server serves BOTH LiteParse's per-page OCR (via `ocr_server_url`) AND, later, the
   Education scan path — design the contract as the shared seam, no LiteParse-specific coupling. Note the
   language-code split (Tesseract "jpn" vs spec "ja"): our server accepts "ja". Latency truth: Paddle ≈7–10s/
   page CPU (budget ≤15s/page, B4) — exceeds the spec's <10s guidance; LiteParse tolerates per-page OCR
   failures (systemic-only error), acceptable.
   **Gate (Mac, mock):** `liteparse_text.py` against a MOCK OCR_API_SPEC server (canned results) → OCR text
   merges into per-page segments and pixel bboxes come back as valid points; server contract pytest validates
   request/response shapes + error taxonomy against the spec. **WS gate (docker):** real Paddle server on the
   JP-scan fixture answers <15s/page with sane boxes (full recall eval = step 10).

8. **`server.py` + `Dockerfile` — the sidecar assembled.**
   FastAPI **:8209**. `POST /ingest`: `require_ns` → guards → route by extension (LiteParse lane; office/
   images through the funnel; `layout_mode==odl` → tables lane) → chunker → additive response
   (`source_kind ∈ {born_digital, ocr, office, image, text}` + chunks/tables/regions/assets — assets via
   pypdfium2 clip crops ONLY, pixel-guarded; v1 assets may be empty pending the descoped image-enumeration).
   `GET /health`: trivial, never awaits parsing (all sync work already threadpooled — C3); add a wedge test
   (health answers <1s WHILE a slow parse runs). No DB, no embed calls, no outbound fetch except
   `SHINRAI_OCR_URL` (loopback/compose network) — D1.
   `Dockerfile` (slim): `default-jre-headless` + LibreOffice + ImageMagick (NO ghostscript — A8) for the
   ingest image; the OCR image adds `libgomp1 libgl1 libglib2.0-0` (C4) and **bakes Paddle det/rec models at
   BUILD time AS the runtime user** (C5 — zero runtime egress); non-root user; ODL JAR vendored unmodified.
   **Gate (Mac):** full pytest suite green against the in-process app (httpx ASGI) — ingest e2e on fixtures,
   health-wedge test, ns-reject, additive-contract snapshot test (response keys superset-only vs a frozen
   `tests/contract_v1.json`). **WS gate:** `docker build` both images green; `curl -F file=@fixture.pdf -F
   tenant_id=t1 -F product=corporate :8209/ingest` returns the contract live.

9. **Gate wiring + mutation-proof drill (CI goes RED on bypass).**
   Wire `cd projects/shinrai/ingest && uv run pytest` into the repo chain: root `package.json` gains
   `test:ingest`; document the command in STATUS.md (this is the repo's FIRST pytest suite — create the
   wiring, don't assume it). Named mutants, each proven RED then reverted:
   - **Mutant A (ns bypass):** delete the `require_ns` call → the missing-tenant 422 test FAILS (load-bearing).
   - **Mutant B (pixel cap):** raise BUDGET ×1000 / drop `MAX_IMAGE_PIXELS` → the huge-MediaBox DoS test FAILS.
   - **Mutant C (coords flip):** remove the ODL bottom-left flip → the table golden-overlay fixture FAILS
     (boxes land off the table — proves the overlay tests actually see coordinates).
   - **Mutant D (zip bomb):** skip pre-expand inspection → bomb fixture test FAILS.
   - **Mutant E (fail-soft inversion):** make odl_tables RAISE instead of `[]` → the engine-failure-still-200
     test FAILS.
   - **Mutant F (contract drift):** rename `chunks[].content` → the additive-contract snapshot test FAILS.
   - **Mutant G (egress):** add a `requests.get("https://…")` to an adapter → the banned-deps/egress AST test FAILS.
   - **Mutant H (moat):** assert `agents/shinrai/tools/` ls count ==10 and `agentApprovals.types.ts` union
     hash unchanged (ingest must not have touched the moat) — wire as a cheap checksum test.
   **Gate:** all mutants RED-verified in the log, reverted, full chain (`npm test` + `test:ingest`) green.

10. **WS real-engine eval — THE quality gate (≥0.907) + live smoke.**
    On the WS (docker, RTX box but Paddle on CPU): build `ingest/eval/` — port the char-bigram recall harness
    (order-insensitive; lineage: `salvage/smoke_jp_scan.py` + WS `~/g0eval/`) and assemble the JA golden set:
    the JP-scan fixtures (regression refs: s104 0.883 · sme003 0.834 · sme005 0.637), born-digital JA
    (309–2858 chars/pg sanity), **≥1 tategaki sample** (LiteParse has ZERO JA fixtures upstream and treats
    rotation as marginalia — this is the named risk), and a furigana page (verify
    `preserve_very_small_text=False` drops furigana cleanly, B6). Fixtures pushed by file path.
    **WS gate (binding, B4/B6):** end-to-end through the REAL sidecar — JP-scan char-bigram recall **≥0.907**;
    born-digital fast path sane (~sub-second/page; never cite a LiteParse speed number — measure ours, B8);
    OCR ≤15s/page. **Only on green is the LiteParse spine blessed** (until then the lane carries the step-5
    marker). Then `git push` + tag the eval numbers into STATUS.md/AGENTS.md.

11. **Adversarial-verify pass + ledger.**
    Per the standing rule (the attack fleets find what builders miss): spawn an adversarial review of
    guards.py + server.py + both engine adapters specifically hunting: path traversal via multipart filename,
    content-type confusion (zip-as-pdf), OCR-server SSRF via a redirected `ocr_server_url`, tempdir races,
    JVM arg injection, oversized multipart fields, and tenant/product smuggling via duplicate form fields
    (array → must 422, same as product.ts). Fix confirmed findings; refute the rest in a ledger
    `agents/ADVERSARIAL-VERIFY-P4S6.md` (mirror the P4·4 ledger format). Re-run the full gate chain.
    **Gate:** ledger committed, zero open confirmed findings, all gates green, pushed (both remotes).

## Sacred-invariant risks to hold
- **#4 on-prem:** the sidecar's ONLY outbound call is `SHINRAI_OCR_URL` (compose-internal). Mutant G + the
  baked-models-at-build rule (C5) enforce zero egress. No gemini/* module is ever lifted — Protocols only.
- **#3 separation:** the sidecar guard is defense-in-depth; **Node remains the namespace owner** — never let
  a future change promote sidecar `tenant_id` to authority. `product` from form field here is acceptable ONLY
  because the caller is the trusted BE (key-gated loopback, P4·7); it must still default-DENY.
- **#2 frozen union:** ingest mints nothing; Mutant H is the tripwire. Never add a `document_ingest` kind.
- **TRUST law:** every bbox that reaches `AnswerCitation` was produced by LiteParse/ODL/Paddle and converted
  in `coords.py` exactly once. bbox is nullable and NEVER gates a citation (protocol.ts:64-67) — docx/xlsx
  chunks ship bbox-null, that is correct behavior, do not "fix" it.
- **Fail-closed vs fail-soft, precisely:** ns/guards/pixel-cap/OCR-needed-but-unreachable = FAIL-CLOSED
  (reject the request). Tables lane / per-page OCR / asset crops = FAIL-SOFT (degrade, keep text ingest) —
  inverting either direction is a bug (Mutants A/E).
- **Additive contract forever:** `chunks[].{index,content}` + `source_kind` are frozen; new data = new keys.
  The snapshot test (Mutant F) is the tripwire. Coordinate convention changes are FORBIDDEN — they break
  silently (the overlay fixtures are the only thing that sees them).
- **License gates at GA:** A3 manifest must ship with the SKU; A4 re-scan on any ODL bump; A12 LiteParse
  recorded Apache-2.0.

## AGPL gate (2026-06-10, adversarial-verify) — RESOLVED CLEAN
The build-time ghostscript assertion (Dockerfile) initially fired, which looked like LibreOffice/
ImageMagick dragging in AGPL ghostscript. **Verified false:** the assertion regex `libgs` was matching
the base image's `libgssapi-krb5-2` (Kerberos, MIT). The REAL `ghostscript`/`libgs10` packages are a
*Recommends* of LibreOffice/ImageMagick and are NOT installed under `--no-install-recommends` (confirmed
by `dpkg` with both present). So the office/image funnel STAYS (§1.2 as written), the image is
AGPL-clean, and the assertion was tightened to match only the real packages
(`ghostscript|libgs[0-9]+|libgs-common`, word-bounded). Lesson: a too-broad license grep is itself a
defect — assert on package identity, not a substring.

## OPEN / FOUNDER
- **None blocking.** Two ratifications to surface at the next checkpoint (proceed meanwhile per §1.2):
  (1) OCR-primary = PaddleOCR is effectively decided by §1.2 — memory lists it as founder-ratify; confirm no
  override pending. (2) If the step-10 JA eval gate FAILS (<0.907), the spine-fallback decision (tune vs
  pypdf re-entry vs LiteParse patch) is founder-gated — do not improvise a second text lane.
