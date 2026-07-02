# SHINRAI Introduction Deck — Requirements Traceability
> Source: `Shinrai_紹介資料 (1).docx` (製品紹介資料)  
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> Implementation plan: `MANUFACTURING-PLAN.md` · Live product: `shinrai.shristyverse.com`

---

## Product promise (deck)

**SHINRAI** = on-prem **local agent** unifying mail, calendar, meetings, files, approvals, and **cited memory** — no cloud on tenant data. Targets manufacturing, finance, and healthcare.

---

## Main features (deck Table 1)

| Feature | Deck | Implementation | Status |
|---------|------|----------------|--------|
| Email (read/write, AI replies) | 📧 | Corporate `/corporate/email` + moat send | ✅ Live |
| Calendar | 📅 | `/corporate/calendar` | ✅ Live |
| Files + AI search | 📁 | Files + Brain GBrain RAG | ✅ Live |
| HMAC approval gate | ✅ | Moat approve-then-send (10 frozen actions) | ✅ Live |
| Cited memory | 🧠 | Bbox citations + Brain search | ✅ Live |

---

## Use case ① — Email → drawing digitization → operator review

| Step | Deck | Module | Status |
|------|------|--------|--------|
| 1 | Auto-detect partner email with drawing | `drawingAttachments.ts` + `drawingEmailHook.ts` (Gmail sync tags `drawing`) | ▶ Sync tags threads; **auto FACTORY job M2.3 pending** |
| 2 | Partner folder auto-sort | Files metadata + `partnerFolderFromEmail` | ▶ Partner slug derived; folder ingest M2.2 pending |
| 3 | Extract dimensions/symbols | FACTORY hybrid OCR + 12B vision + verify-redo | ▶ Plates OK; shafts M1.4+ |
| 4 | Instruction text export | `factory_kernel/spec_text.py` + `FactorySpecPanel` | ✅ Shipped 2026-07-01 |
| 5 | Sketch + text side-by-side review | `/factory/sketch` + spec panel | ✅ Shipped |
| Corporate entry | Drawings nav | `/factory/drawings` (FACTORY only) | ✅ Shipped |

---

## Use case ② — Past quote matching → quote draft

| Step | Deck | Module | Status |
|------|------|--------|--------|
| 1 | Job brief input | `/factory/quotes` textarea | ✅ Shipped |
| 2 | Search past quotes | `POST /agent/quotes/match` → GBrain | ✅ Shipped (Brain corpus) |
| 3 | Similar cases list | Quotes UI match cards | ✅ Shipped |
| 4 | Quote draft DOCX/PDF | Genius + template | ⏳ M3.4 |
| 5 | Moat approve → customer | Existing email moat | ✅ Engine live; quote action via files/email |

---

## Use case ③ — Sketch → CAD → quote one-flow

| Phase | Deck | Status |
|-------|------|--------|
| Scan → AI → CAD (DXF/DWG) | OpenSCAD today; DXF M4.1 | ▶ OpenSCAD + 3D preview; **DXF deferred** |
| Spec handoff → quote match | M4.2 unified object | ⏳ |
| Single timeline workspace | M4.3 | ⏳ |

---

## Security (deck)

| Item | Status |
|------|--------|
| Local processing only | ✅ On-prem stack |
| HMAC approval gate | ✅ Moat loop proven live |
| Cited answers | ✅ Brain bbox TRUST |

---

## Phased delivery (see MANUFACTURING-PLAN.md)

| Phase | Scope | ETA |
|-------|-------|-----|
| **M0** | FACTORY sketch cockpit | ✅ Done |
| **M1** | Trustworthy extraction + clarify + tolerance + verify-redo + 2D→3D preview | ▶ ~90% |
| **M2** | Email → folder → async FACTORY → operator cockpit | 4–6 weeks |
| **M3** | Quote corpus + structured match + draft | 6–8 weeks |
| **M4** | DXF/DWG + one-flow CAD→quote | 8–12 weeks |

---

## What “everything it requires” means

The deck describes a **full manufacturing vertical** on top of SHINRAI Corporate + FACTORY — not a single sprint. This repo now has:

1. **Live corporate agent** (deck core features)  
2. **FACTORY SKU** (use case ③ phase 1 — sketch → OpenSCAD → 3D preview)  
3. **New surfaces** aligned to the deck: spec text panel, Drawings nav, Quotes match cockpit  
4. **Documented gap list** (M2–M4) with exit gates in `MANUFACTURING-PLAN.md`

Next founder-gated work: real JP drawing corpus (M1.4), email→FACTORY automation (M2), quote PDF ingest (M3.1).
