# FACTORY Roadmap — Sketch → parametric CAD → quote (on-prem)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

> **Live pipeline (read this first):** [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md)
> (18 steps, 2026-09-14) · file map [`FACTORY-CAD-WORKING-TREE.md`](FACTORY-CAD-WORKING-TREE.md).
> This roadmap is the July 2026 slice board. It is **not** the live CAD map.

> **Product vision (founder deck):** `Shinrai-Factory/SHINRAI_Secure_Local_AI_JP.pdf` ·
> `Shinrai-Factory/Shinrai_Secure_Local_AI_EN.pptx` — 100% local, unified workspace, HMAC moat,
> bbox/citation TRUST. FACTORY = the **manufacturing SKU** end-to-end line:
> **email/drawing ingest → AI read → parametric CAD → operator verify → past-quote RAG → moat-gated send.**

---

## Team status board (2026-07-10) — read before picking up FACTORY work

> **Purpose:** avoid duplicate effort. Update this section when you start/finish a slice.
> **Active lane:** Cursor/Codex agent · **WS deploy:** `shinrai.shristyverse.com/factory/*`
> **Do NOT rebuild:** `projects/dimdraft/` (stale) · standalone Vite Factory SPA was removed; main FE owns Factory.

### ✅ Production-hardening implementation (2026-07-10; WS corpus proof pending)

| Slice | What | Local proof |
|-------|------|-------------|
| Readiness law | Server-derived draft/review/quote-ready; no operator-confirmed bypass; RFQ/exports use quote-ready | kernel + FE/BE gates |
| Per-part workflow | OCR part catalog, tenant-scoped async select/split, mandatory picker | catalog/kernel + typecheck |
| Geometry honesty | Evidence-only hole solver; formed L/tray/hopper CadQuery/OpenSCAD/DXF parity; STEP metrics | emitter/golden unit tests |
| Multi-view | All selected pages fused; dimensions retain page/view/region/bbox anchors; QA unavailability blocks | vision 24/24 |
| Async UX | 202 finalize/instruct/select, nonce idempotency, refresh resume, truthful draft/review states | FE build + API smoke |
| Release gate | False-ready scoring, artifact/bounds/volume checks, 69-PDF thresholds, richer browser gate/doctor | honesty 3/3 + script syntax |

### ✅ Shipped & verified (2026-07-08)

| Slice | Owner | What | Proof |
|-------|-------|------|-------|
| **Pipeline v2 (Pipeline A)** | Codex | `dispatch.py` + `engineering_parser/` + `constraint_graph` + `ir_from_constraints` + `pipeline_a.py`; default `FACTORY_PIPELINE_MODE=pipeline_a`; Qwen on every drawing | WS workflow verify `ja_plate_t10.png` → ready + Pipeline A metadata |
| **P5.4 sheet-metal bend** | Codex | `sheet_bend` SketchIR op + L-profile polygon + verify bend gate | Unit: `test_constraint_graph.py` bend fixture passes verify |
| **P8.2 STEP AP242** | Codex | CadQuery export AP242 try + compile sidecar `ap242` flag | Compile fail-soft on older CadQuery `schema` kw |

### ✅ Shipped & verified (2026-07-03)

| Slice | Owner | What | Proof |
|-------|-------|------|-------|
| P3 genius loop | Codex | `cad_extraction.md` + `cad_reverify.md` + `qa_review.py` + soft/hard clarify | AIテストデータ eval: **zero wrong-CAD**; 633-DUY plate+6 holes → ready |
| P6.1 polygon clarify | Codex | `factoryIr.ts` + `FactoryClarifyPanel` — polygon/revolve, no 100×60 overwrite | Live API: 8-point revolve IR preserved; PATCH → `rotate_extrude` SCAD |
| P6.2 contrast | Codex | Light surface cards for clarify + tolerance on dark viewport | Deployed WS `core-fe --no-cache` |
| P6.3 draft preview | Codex | `_try_clarify_preview` + FE stack (preview above clarify panel) | Backend emits draft SCAD/PNG while `needs_clarify` |
| **P11.0 in-app corpus eval** | Codex | `FactoryEvalPanel` on `/factory/sketch` — run Files library PDFs one-by-one, tier badges, localStorage status | Live: 280 PDFs in library → dedupe+manifest filter → 69 corpus |

### ▶ In progress / next (claimed — do not overlap)

| Slice | Owner | Status | Notes |
|-------|-------|--------|-------|
| **P4.1–P4.4** | Codex | annotations shipped; chat follow-up open | SketchIR `annotations[]` + Factory assistant `:8805` verify chat |
| **CAD-J runtime** | Codex | ✅ shipped | `cad_j_planner.py` + `metadata.cad_j` reflection; `CAD-J-PLAN.md`; `export_cad_j_traces.py` |
| **CAD-J train** | — | open | QLoRA reflection SFT on WS; J-lens/SAE eval-gated only |
| P6.4 spec↔IR sync | — | open | Editable spec textarea round-trip |
| P6.5 readiness contract | Codex | ✅ built | Advisories remain review-required; no overloaded Ready |
| P7 Fugu conductor | — | open | Extend Corporate Conductor to factory job DAG |
| P8.1 CadQuery emitter | ✅ | `emit_cadquery.py` from SketchIR resolver |
| P8.2 STEP + DXF export | ✅ | `factory-compile` sidecar :8422 + `emit_dxf.py` |
| P10 quotes cockpit | partial | BE routes exist | FE `/factory/quotes` expanded — finish eval + moat send |

### Architecture locks (do not revert without founder gate)

- **Production path:** SketchIR → deterministic `emit_openscad` (NOT raw model SCAD)
- **Thinker:** Gemma 4 26B + mmproj `:8003` · vision `enable_thinking:false` for JSON
- **Workers (eval-gated):** CAD-finetuned 4–9B VLMs propose IR only; never bypass verify
- **OSS:** pattern-steal + eval-gate; see P8 table below

### Known gaps (not bugs — tracked)

- WS full-corpus proof remains: 69 terminal, zero false-ready, easy ≥80%, standard ≥60%, complex ≥40%
- Complex multi-view shafts → often `needs_clarify` (correct fail-closed)
- Forgejo push needs `ops/forge-tunnel.sh` when tunnel down

---

## Doctrine (non-negotiable)

1. **Parametric code, not meshes** — manufacturing outputs must be editable, dimension-driven, and
   exportable (STEP/STL/DXF). Meshes are preview-only; the moat is structured IR + deterministic emit.
2. **TRUST law** — deterministic extractors/emitters own numbers and topology; VLMs **propose SketchIR**
   (or verified annotation layers), never ship unverified executable CAD. Every claim traces to source.
3. **Fail-closed** — wrong solid shipped = failure; faithful spec + `needs_clarify` = success.
4. **On-prem only** — no cloud LLM/OCR on tenant drawings. Eval-gate any OSS model before product wiring.
5. **Edu⟂Corp⟂Factory** — factory jobs, brain, runtime, blobs are tenant-scoped factory product plane only.

### Genius loop (shipped 2026-07-03)

**Think → Verify → Act → Reverify** — not free-form model rambling (26B CoT burns token budget and breaks JSON):

| Step | Owner | What |
|------|--------|------|
| **Think** | 26B + `vision/skills/cad_extraction.md` | One compact pass: read drawing → SketchIR JSON (`enable_thinking:false`) |
| **Verify** | `factory_kernel.verify` + `clarify_policy.py` | Schema, OCR cross-check, soft vs hard clarify |
| **Act** | `emit_openscad` (+ future CadQuery lane) | Deterministic parametric output |
| **Reverify** | `qa_review.py` + operator UI | Genius QA flags only; chat/agent for handwriting confirm |

---

## Founder use cases → roadmap map

| Deck slide | Use case | Roadmap phase | Status |
|------------|----------|---------------|--------|
| UC① | Handwritten drawing → digital spec + auto sort | P4 ingest + P5 annotations | ▶ partial |
| UC① step 5 | Side-by-side verify + correction area | P6 FE + P7 chat harness | ▶ partial |
| UC② | Past quote RAG → draft estimate | P10 Quotes + gbrain-factory | ▶ wired, eval pending |
| End-to-end highway | Scan → AI → **CAD (DXF/DWG)** → quote → approve | P8–P10 | OpenSCAD today; STEP/DXF P8 |
| 3 pillars | Local · HMAC · cited answers | Platform (shipped) | ✅ |

---

## Shipped ✅

### P0 — Kernel + emitter

- SketchIR schema + pydantic validation (`factory_kernel/ir.py`)
- Resolver: rect / circle / polygon / revolve + holes
- OpenSCAD emitter + pytest gates + golden IR fixtures
- Render sidecar (OpenSCAD docker `:8421`)

### P1 — Vision + API

- Gemma 4 26B + mmproj vision → SketchIR (`vision/extract_sketch.py`, hybrid OCR merge)
- Job pipeline: upload → extract → validate → emit → render (`api/main.py :8420`)
- Fail-closed 422 + clarify; tenant-scoped jobs
- Customer eval corpus: `ai-test-data` (easy/standard/complex) + `run_ai_test_eval.py`

### P2 — Product FE + WS deploy

- Production sketch cockpit: `/factory/sketch` in main FE (not standalone Vite SPA)
- Core BE proxy `/agent/factory/*` → factory sidecar
- WS: `shinrai-factory` container in product compose

### P3 — Clarify + tolerance + genius skill ✅ (2026-07-03)

- [x] `PATCH /jobs/{id}/ir` operator round-trip (re-emit + render)
- [x] `build_tolerance_report()` — requested vs resolved dimensions
- [x] **`cad_extraction.md` / `cad_reverify.md`** genius skills + fail-soft loader
- [x] **`clarify_policy.py`** — soft (best-estimate CAD + advisory notes) vs hard (block SCAD)
- [x] **`qa_review.py`** grounded REVERIFY (downgrade only, thinking-off, fail-soft)
- [x] **`document_context.py`** — material, qty, thickness from OCR
- [x] Verify gates: `degraded_disk`, `feature_count_underfit`, dimension mismatch
- [x] `enable_thinking:false` for vision JSON on llama.cpp (measured on AIテストデータ)
- [ ] Complex drawing auto-ready rate (eval-gated; most complex → review is correct today)

---

## P4 — Handwriting & annotation harness ▶ NEXT

Real client PDFs mix **labeled geometry**, **handwritten notes** (品名/材質/個数/メモ), and **corrections**
(crossed-out numbers, overwritten dims). The model must separate these; the **Factory assistant chat**
confirms with the operator before IR commits.

- [x] **P4.1 SketchIR `annotations[]`** — schema + parse gate (`note|correction|qty|material|finish`) (2026-07-03)
- [ ] **P4.2 Vision skill v2** — classify title-block vs geometry vs handwriting; `supersedes` for crossed values
- [ ] **P4.3 Verified-facts store** — per-job + optional tenant memory; merge on redo
- [ ] **P4.4 Factory assistant clarify loop** — runtime `:8805` presents recognized notes/corrections; user confirm or type override → persisted facts
- [ ] **P4.5 Eval** — AIテストデータ subset with red-pen / 黒皮 t12 / 個数 annotations; measure false-geometry rate

Pattern-steal (not code-lift): [earthtojake/text-to-cad](https://github.com/earthtojake/text-to-cad) verify/review loop · [Artifex](https://github.com/islamnurdin/Artifex/) in-viewport copilot UX.

---

## P5 — Geometry coverage (beyond flat plate)

Current emitter handles **plate + holes**, **polygon extrude**, **revolve shaft**. Client L-brackets, bends,
and multi-view pages need honest topology — not collapsed rects.

- [ ] **P5.1 Polygon profile from dimension graph** — L/C/Z profiles from labeled dims (not 100×60 defaults)
- [ ] **P5.2 Multi-hole patterns** — `n-øD` callouts, arrays, PCD when dimensioned
- [ ] **P5.3 Multi-view fusion** — third-angle orthographic → single 3D profile (skill already instructs; emitter must follow)
- [x] **P5.4 Sheet-metal / bend** — `sheet_bend` SketchIR op + L-profile polygon IR; verify allows formed parts (2026-07-08 Pipeline v2)
- [ ] **P5.5 Fillets/chamfers** — R/C callouts as soft notes until kernel supports (or STEP post-process)

---

## P6 — Sketch cockpit UX ▶ (bugs from live testing)

- [x] **P6.1 Polygon/revolve clarify panel** — profile point editor, mode pill, confirm extracted profile; no rect overwrite (2026-07-03)
- [x] **P6.2 Tolerance table contrast** — light surface card on dark viewport (2026-07-03)
- [x] **P6.3 Partial preview** — draft SCAD/PNG while `needs_clarify`; preview stacked above clarify panel (2026-07-03)
- [ ] **P6.4 Spec panel ↔ IR sync** — editable spec textarea should round-trip to SketchIR dimensions
- [ ] **P6.5 Advisory notes on Ready** — soft clarify bullets visible without hiding 3D (shipped backend; polish UX)

---

## P7 — Fugu-style orchestrator (Factory DAG)

> **Global workspace direction:** [GLOBAL-WORKSPACE-PLAN.md](GLOBAL-WORKSPACE-PLAN.md)
> defines the evidence-backed CAD workspace that evolves existing CAD-J from
> post-hoc reflection to active routing. This is not a claim to reproduce an
> internal model J-space; deterministic SketchIR remains manufacturing truth.

Extend Corporate **Conductor** pattern to FACTORY job steps — Worker plans, Thinker reads, Verifier gates:

```
ingest → annotate? → vision_extract → merge_ocr → verify → qa_reverify → emit → render → [chat_clarify?] → ready
```

- [ ] **P7.1 `factory_conductor.py`** — E4B/Worker JSON plan: `{needs_annotate, needs_redo, complexity, part_family}`
- [ ] **P7.2 Step budget + observability** — per-job trace in metadata; timeout fail-soft
- [ ] **P7.3 Eval gate** — labeled AIテストデータ turns vs heuristic-only routing

Orchestrator = **12B/E4B Worker**; vision/QA = **26B Thinker**; deterministic kernel = **Act** (unchanged).

---

## P8 — CAD Worker eval lane (OSS models, on-prem)

> Industry direction: **vision/text → parametric code → kernel compile → STEP/STL/DXF**.
> SHINRAI adopts **pattern-steal + eval-gate**; production path stays SketchIR → deterministic emit until eval wins.

### Eval candidates (local GGUF / llama-server — NOT Ollama cloud)

| Model / project | License | Output | SHINRAI role | Gate |
|-----------------|---------|--------|--------------|------|
| [CAD-Coder](https://arxiv.org/html/2505.14646v1) (Qwen2.5-Coder-32B) | Apache/MIT | CadQuery Python | Heavy Worker; JA sketch eval | Syntax + IoU vs SketchIR baseline |
| [Zero-to-CAD-1m / ADSKAILab](https://huggingface.co/datasets/ADSKAILab/Zero-To-CAD-1m) | Check card | Multi-op sequences | Training/eval corpus reference | — |
| [C3D-v0 / Gemma](https://huggingface.co/numinousmuses/C3D-v0) | Gemma terms | CadQuery | Small local Worker smoke | Same |
| [Qwen3.5-9B-OpenSCAD-Instruct](https://huggingface.co/Max2475/Qwen3.5-9B-OpenSCAD-Instruct) | Check card | OpenSCAD | Fast Worker behind IR schema | Must pass verify; tiny train set |
| [qwen2.5-3B-vl-openscad](https://huggingface.co/adrlau/qwen2.5-3B-vl-openscad-v1.0) | Apache-2.0 | OpenSCAD | Spare-VRAM Worker | JA fixture eval |
| OpenECAD ~4.2B | Check card | CAD ops seq | Reference only | — |

**Adoption rule:** Worker may propose **SketchIR JSON** or **draft SCAD/CadQuery** → always through
`verify_sketch_ir` + compile check → never bypass. Beat 26B+skill on AIテストデータ **and** zero wrong-CAD regressions.

### Compiler stack (eval-gated product path)

| Engine | License | Role |
|--------|---------|------|
| [CadQuery](https://github.com/CadQuery/cadquery) | Apache-2.0 | Primary target kernel (OCCT); STEP export |
| [build123d](https://github.com/gumyr/build123d) | Apache-2.0 | Modern API; complex sketches/sweeps |
| OpenSCAD (current) | GPL-2.0 | Preview + simple plates; keep for fast iterate |
| FreeCAD Python / [Artifex macro](https://github.com/islamnurdin/Artifex/) | LGPL | Optional client-site macro path; not shipped in v1 |
| `cq-cli` / headless OCCT | — | Compile + STEP/STL export sidecar |

- [x] **P8.1 CadQuery emitter from SketchIR** — `emit_cadquery.py` + compile sidecar
- [x] **P8.2 STEP + DXF export** — OCCT via CadQuery; kernel DXF for 2D profile
- [ ] **P8.3 Compile-verify sandbox** — `adapters/compile_verify.py` scaffold ✅; wire into job pipeline next
- [ ] **P8.4 CAD Worker A/B** — ws side port eval script; one GPU model at a time (`ops/ws-llm-switch.sh`)

Pattern-steal: [CADAM](https://github.com/Adam-CAD/CADAM) (browser parametric UX) · text-to-cad skills library.

---

## P9 — Email → drawing → CAD highway (UC① full loop)

Aligns with deck **STEP 1–5** and main Corporate email stack.

- [ ] **P9.1 Factory email ingest** — detect drawing attachments; auto-folder by client (tenant blob + gbrain-factory)
- [ ] **P9.2 Email body → `document_context`** — 材質/数量/納期/加工指示 merged into spec_text
- [ ] **P9.3 One-click sketch job from email** — attachment → factory job; link back to thread
- [ ] **P9.4 Operator confirmation screen** — source sketch + extracted spec + 3D + correction panel (deck UC①-5)
- [ ] **P9.5 DXF/DWG export** — 2D profile export for legacy CAM (deck CAD出力)

---

## P10 — Quote intelligence (UC②)

- [ ] **P10.1 Similar-job retrieval** — gbrain-factory over past quotes/orders (deck STEP 2–3)
- [ ] **P10.2 Quote draft generation** — genius + cited past jobs; JA keigo templates
- [ ] **P10.3 Moat-gated send** — `quote_send` or email mint → approve (frozen union subset)
- [ ] **P10.4 `/factory/quotes` cockpit** — funnel UI matching deck; link to sketch job IR

---

## P11 — End-to-end eval & GA

- [ ] **P11.1 AIテストデータ full corpus gate** — 69 PDFs via **Sketch → Corpus eval** panel + `run_ai_test_eval.py`; metrics: wrong-CAD=0, ready rate by tier
- [ ] **P11.2 Customer pilot checklist** — 飯田製作所-class bent plate, flange, shaft fixtures
- [ ] **P11.3 Operator time study** — deck claim: hours → tens of minutes (measure, don't assert)
- [ ] **P11.4 Brand + SKU** — FACTORY sellable separate from Corporate/Education

---

## OSS reference index (research 2026-07-03)

Curated for local-first sketch-to-CAD; **eval before adopt**:

- **Models:** CAD-Coder · Zero-to-CAD-1m · C3D-v0 · Qwen VL OpenSCAD finetunes · OpenECAD
- **Kernels:** CadQuery · build123d · FreeCAD API · OpenSCAD (preview)
- **Agent UX:** text-to-cad skills · CADAM · Artifex
- **NOT adopted as-is:** cloud Ollama pull paths, raw mesh generators, GPL stack in core product without license gate

Canonical code: `projects/shinrai/factory/` (`projects/dimdraft/` = stale duplicate).

---

## Immediate next steps (STATUS-aligned)

1. **P4.1–P4.4** — Annotations + Factory chat verify loop (**Codex claimed 2026-07-03**)
2. **P6.4** — Spec panel ↔ IR sync
3. **P8.1** — CadQuery emitter from SketchIR
4. **P8.4** — Smoke-eval Qwen3.5-9B-OpenSCAD + qwen2.5-3B-vl on 5 fixture sketches (WS eval window)
5. **P11.1** — Full AIテストデータ corpus gate (69 PDFs)
