# SHINRAI Manufacturing Plan
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> Source of truth: `Shinrai_紹介資料 (1).docx` (製品紹介資料)  
> Last updated: 2026-07-01

This plan maps the **Shinrai introduction deck** (local agent for manufacturing) to what we build in SHINRAI-WS, what is already live, and the phased path to the full vision described in the document.

---

## 1. What the document promises

**SHINRAI** = a **local agent** that unifies mail, calendar, meetings, files, approvals, and **cited memory** — all on-prem, no cloud on tenant data.

For **manufacturing**, the deck defines three end-to-end use cases:

| # | Use case (deck) | One-line promise |
|---|-----------------|------------------|
| **①** | メール受信 → 図面デジタル化 → オペレーター確認 | Partner email with handwritten drawing → auto-sort → AI extract dimensions/symbols → **sketch + text side-by-side** for operator review/edit |
| **②** | 過去見積マッチング → 見積自動作成 | New job brief → search past quotes/orders → similar-case ranking → **quote draft** → moat approve → send |
| **③** | 手書き図面 → CAD → 見積ワンフロー | Scan sketch → AI → **CAD output (DXF/DWG)** + spec → past-quote match → quote draft → approve → customer |

Cross-cutting (all three): **HMAC approve-then-send**, **bbox/citation TRUST**, **JA+EN**, **100% on-prem**.

---

## 2. How this maps to our codebase today

```
┌─────────────────────────────────────────────────────────────────────────┐
│  SHINRAI Corporate SKU (live: shinrai.shristyverse.com)               │
│  Email · Calendar · Meetings · Files · Brain · Approvals · Assistant    │
│  ✅ Built · ✅ Moat · ✅ GBrain RAG · ✅ Bbox citations                 │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ extends
┌───────────────────────────────▼─────────────────────────────────────────┐
│  FACTORY SKU (/factory/sketch) — Use case ③ Phase 1 core                │
│  Handwritten sketch → hybrid OCR + 12B vision → SketchIR → OpenSCAD     │
│  → headless render · CAD-style UI (source ↔ render · Script tab)        │
│  ▶ In progress — v1 plates/holes/extrude working; complex drawings next │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ future
┌───────────────────────────────▼─────────────────────────────────────────┐
│  Manufacturing vertical pack (not started)                                │
│  ① Email→folder→extract→operator cockpit                                 │
│  ② Quote RAG + draft generation                                          │
│  ③ Phase 2: spec handoff sketch → quote                                    │
└─────────────────────────────────────────────────────────────────────────┘
```

| Deck step | SHINRAI module today | Status |
|-----------|----------------------|--------|
| Local agent workspace | Corporate + Education + **Factory** SKUs | ✅ Live |
| Email receive + detect drawing | Corporate Email + ingest | ✅ Email live; **no drawing-specific triage yet** |
| Partner folder auto-sort | Files + Brain | ⚠️ Manual upload; **no partner rules engine** |
| AI dimension/symbol extract | FACTORY hybrid (ingest OCR + Gemma 12B vision) | ▶ **Working for simple plates**; complex shaft drawings next |
| Sketch + text side-by-side review | `/factory/sketch` CAD cockpit | ✅ Shipped 2026-07-01 |
| CAD output (DXF/DWG) | OpenSCAD only | ❌ v2 — deck asks DXF/DWG |
| Past quote search | GBrain RAG | ✅ Engine exists; **no quote corpus / schema yet** |
| Quote draft generation | Assistant + moat | ⚠️ Generic; **no quote template / pricing IR** |
| Approve → customer | Moat HMAC gate | ✅ Live (email send) |

---

## 3. WS stack decision (2026-07-01)

What we tested and what we chose for **this WS** (sarkaar Gemma-4 QAT stack, RTX 6000 Ada 48 GB):

| Endpoint | Model | Role | Verdict for FACTORY |
|----------|-------|------|---------------------|
| `:8003` | Gemma-4 12B text (`sarkaar-genius`) | BE / agent genius | ❌ **No mmproj** — 500 on images |
| `:8004` | Gemma-4 E4B + mmproj (`sarkaar-basic`) | Fast lane | ⚠️ Multimodal but **misses holes** on plates |
| `:8005` | Gemma-4 **12B + mmproj** (`factory-vision`) | **FACTORY sketch vision** | ✅ **Best balance** — reads plate + holes; ~10 GB VRAM |
| `:8006` (eval only) | Qwen-AgentWorld-35B-A3B | Agentic world model | ❌ **Text-only**, heavy thinker — not for sketch vision |
| Archive | Gemma-4 **26B + mmproj** | Future upgrade | ⏳ Strongest quality; needs **GPU swap** (~28 GB) — eval-gated |

**Operational wiring (locked in):**

- `ops/ws-factory-vision-12b.sh` — starts `:8005` factory-vision (setsid, survives SSH)
- `ops/ws-product-deploy.sh` — ensures vision server is up before product smoke
- `deploy/product/docker-compose.yml` — factory sidecar defaults to `:8005` / `factory-vision`
- `~/.shinrai/product.env` — `SHINRAI_FACTORY_VISION_URL` + `_MODEL` overrides
- `extract_sketch.py::_normalize_vision_ir` — coerces VLM loose JSON → strict SketchIR
- `merge.py` — OCR-trusted numbers; **inject φ hole** when vision misses it

**After WS reboot:** run `bash ops/ws-factory-vision-12b.sh` (or full `ws-product-deploy.sh`).

---

## 4. Phased roadmap (aligned to the deck)

### Phase M0 — FACTORY sketch cockpit ✅ (done 2026-07-01)

- [x] FACTORY third SKU (`/factory/*`) + JWT product switch
- [x] Hybrid OCR + vision pipeline + OCR fallback
- [x] OpenSCAD emit + xvfb headless PNG preview
- [x] CAD-style UI: **source sketch ↔ render**, Render / Script tabs
- [x] Synthetic handwritten eval corpus (14 fixtures) + WS verify scripts
- [x] 12B multimodal vision on `:8005` + IR normalization

**Exit gate:** 14/14 synthetic uploads `status=ready` via browser; eval gates `ir,ocr,api,hybrid` green.

---

### Phase M1 — Trustworthy extraction ▶ (~90%)

Goal: match deck Step 3–5 for **typical plate/bracket sketches** (not full GD&T yet).

| Work item | Why (deck) | Deliverable | Status |
|-----------|------------|-------------|--------|
| **M1.1** Vision + OCR merge hardening | "寸法・記号を認識" | Stable holes (φ from OCR when vision wavers); thickness → extrude | ✅ |
| **M1.2** Clarify round-trip UI | "オペレーターが確認・修正" | Interactive clarify on `/factory/sketch` | ✅ |
| **M1.3** Tolerance overlay | Trust | Requested vs rendered dimension diff on preview | ✅ |
| **M1.3b** Verify-and-redo loop | Wrong topology → clarify not silent plate | `verify.py` + critique + 1 redo | ✅ 2026-07-01 |
| **M1.3c** 2D → 3D preview solid | CAD viewer always shows solid | Default thin `linear_extrude` when no op | ✅ 2026-07-01 |
| **M1.3d** Spec text panel | Deck Step 4–5 図面＋テキスト | `spec_text.py` + `FactorySpecPanel` | ✅ 2026-07-01 |
| **M1.4** Complex drawing eval set | Real factory input | JP engineering drawings in factory corpus | ⏳ |
| **M1.5** Optional 26B vision eval | Accuracy ceiling | Swap vision to 26B+mmproj; measure recall | ⏳ |

**Exit gate:** `plate_with_hole` + 3 real JP fixtures ≥90% dimension recall; operator can fix one clarify field and re-render without re-upload.

---

### Phase M2 — Use case ① Email → drawing digitization (4–6 weeks)

Goal: deck flow **STEP 1–5** inside Corporate SKU.

```
Email (IMAP) → detect drawing attachment → partner folder (Files)
    → FACTORY job (async) → notify operator
    → Cockpit: mail context + sketch + extracted spec text + edit → moat commit → archive
```

| Work item | SHINRAI touchpoints |
|-----------|---------------------|
| M2.1 Drawing attachment classifier | Email triage (fast lane) + mime/extension rules | ✅ `drawingAttachments.ts` |
| M2.2 Partner → folder routing | Files metadata + tenant rules table | ⏳ |
| M2.3 Async FACTORY job from email | BE executor after moat / factory enqueue | ⏳ |
| M2.4 Operator review surface | `/corporate/drawings` + `/factory/sketch` spec panel | ▶ Nav + spec shipped |
| M2.5 Spec text synthesis | `spec_text.py` + editable panel | ✅ |

**Exit gate:** Live demo — Gmail test message with sketch PNG → appears in partner folder → operator opens side-by-side review → approved spec + SCAD stored in Brain.

---

### Phase M3 — Use case ② Past quote matching (6–8 weeks)

Goal: deck **STEP 1–5** for quotations.

| Work item | Notes |
|-----------|-------|
| M3.1 Quote corpus ingest | PDF/XLSX past quotes → GBrain ns=corporate; chunk + table extract |
| M3.2 Quote record schema | `{customer, part, material, qty, unit_price, lead_time, date, outcome}` |
| M3.3 Similar-case retrieval | `POST /agent/quotes/match` (GBrain-backed) | ▶ Shipped |
| M3.4 Quote draft generator | Structured JSON → DOCX/PDF template (moat-gated) | ⏳ |
| M3.5 Assistant + UI | `/corporate/quotes` cockpit | ▶ Shipped |

**Exit gate:** Given a brief ("アルミ切削500個…"), system returns top-3 similar quotes + editable draft; moat approve → file lands in Files.

---

### Phase M4 — Use case ③ One-flow CAD → quote (8–12 weeks)

Goal: deck **Phase 1 + Phase 2** handoff.

| Work item | Notes |
|-----------|-------|
| M4.1 DXF/DWG export | OpenSCAD → FreeCAD headless or dedicated DXF emitter from SketchIR |
| M4.2 Spec handoff object | SketchIR + SCAD + DXF + `{material, ops, qty}` → quote matcher input |
| M4.3 Unified manufacturing workspace | Single timeline: scan → CAD → match → quote → approve |
| M4.4 Qwen-AgentWorld (optional) | Multi-step **planning** agent for M2–M4 orchestration — text-only, eval-gated, not sketch vision |

---

## 5. What we explicitly defer

| Item | Reason |
|------|--------|
| Full GD&T / assemblies / threads | Deck v1 scope is plates + holes + extrude; document's complex shaft is M1.4+ target |
| Cloud OCR / cloud CAD APIs | Invariant #4 on-prem |
| Qwen-AgentWorld as vision | Text-only MoE; tested — not multimodal |
| 26B vision as default on this WS | VRAM contention with live product genius; keep as eval upgrade path |
| `dimdraft/` sibling project | Duplicate of FACTORY kernel — **consolidate into `projects/shinrai/factory`** or archive |

---

## 6. Immediate next actions (this week)

1. **M1.4:** Add real JP drawings (Hohlwelle shaft + 4 plates) to factory eval corpus on WS.
2. **M2.3:** Wire email attachment → async FACTORY job + partner folder routing.
3. **M3.1:** Ingest sample past-quote PDFs into Brain for quote match demos.
4. **M4.1:** Spec DXF export path (OpenSCAD → DXF or SketchIR emitter).
5. **Docs:** `SHINRAI-INTRO-DECK.md` traceability (this commit).

---

## 7. Success metrics (from the deck's "Before / After")

| Metric | Before (deck) | Target with SHINRAI |
|--------|---------------|---------------------|
| Drawing digitization | Manual trace + re-key | Upload/email → AI extract ≤2 min |
| Transcription errors | High (manual) | OCR-trusted numbers + operator clarify |
| Quote research time | Hours searching past files | ≤30 s similar-case retrieval |
| Quote draft | Blank page | Moat-gated draft from matched case |
| Data egress | Cloud AI risk | Zero — all models + data on WS |

---

## 8. Reference

- Product intro: `~/Downloads/Shinrai_紹介資料 (1).docx`
- FACTORY product: `projects/shinrai/factory/docs/PRODUCT.md`
- FACTORY roadmap: `projects/shinrai/factory/docs/ROADMAP.md`
- WS vision ops: `ops/ws-factory-vision-12b.sh`
- Eval: `ops/ws-factory-sketch-verify.sh`, `projects/shinrai/factory/datasets/README.md`
