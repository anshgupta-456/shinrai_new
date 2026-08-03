---
title: Spark / SIL / Desktop — future programme roadmap (nothing missed)
description: >-
  Cross-document future roadmap after Phase 4 ARB Decision B. Maps every open
  item from foundation checklist, Phase 5 design, Decision B carry-forward,
  desktop Stages 0–12, platform integration, and deferred GPU OS work into
  named phases so nothing is orphaned. Audit-closed 2026-08-02.
date: 2026-08-02
last_updated: 2026-08-02
---

# Future programme roadmap (Spark · SIL · Desktop)

!!! info "How to use this doc"
    This is the **forward plan**. Status of what already shipped lives in
    [spark-foundation-status-checklist](../architecture/spark-foundation-status-checklist-2026-08-02.md)
    and phase progress ledgers. If something is open in those docs, it must
    appear in a phase below (or in **Explicitly out / superseded / deferred**).

| Field | Value |
|---|---|
| As of | 2026-08-03 |
| Last closed programme | **Phase 6 Desktop** — Stages 0–12 green · [exit ARB](../architecture/sil-phase6-exit-arb-2026-08-03.md) |
| Next build programme | **Parallel tracks** — platform live cutover · B9 appliance prove · DT-2 compact scheduler ([parallel ledger](spark-parallel-tracks-2026-08-03.md)) |
| Phase 5 status | **COMPLETE** 2026-08-03: C1–C7 pass · exit ARB **B signed** · C3 product OCR closed |
| Phase 6 status | **COMPLETE** 2026-08-03: Stages 0–12 · tool-loop → SIL cutover · [progress](spark-phase6-progress.md) |
| Authority for P5 | [spark-phase5-design](spark-phase5-design.md) · [agent brief](spark-phase5-agent-brief.md) · [exit ARB](../architecture/sil-phase5-exit-arb-2026-08-02.md) |
| Completeness rule | §10 — orphan open items must be added here |

---

## 0. Already done (do not reopen)

| Programme | Bar | Evidence |
|---|---|---|
| **Spark Phase 1–3** (H200) | Runtime + OADs + exit gate | [spark-phase3-progress](spark-phase3-progress.md) · [OAD closure](spark-phase3-oad-closure-2026-08-02.md) |
| **Phase 4 SIL** | Source P4-M1…M10 · hermetic **130** · H200 null-probe chat/search/OCR · OAD-P4-1…7 as-built | [spark-phase4-progress](spark-phase4-progress.md) · [exit ARB SIGNED B](../architecture/sil-phase4-exit-arb-2026-08-02.md) |
| **Spark freeze for SIL** | No scheduler/ABI edits for SIL exit | Held |
| **Platform integration A–C, J–K hermetic** | SparkClient + adapters + hermetic smokes | [platform-integration-progress](platform-integration-progress.md) |

**Honesty:** Phase 4 did **not** deliver real Gemma quality, resident embed/rerank product proof, real Unlimited-OCR bytes, desktop-owned RunStore, or Hermes fencing — those are **Phase 5+** ([entry conditions](../architecture/sil-phase5-entry-conditions-2026-08-02.md)). Platform live cutover is **not** hermetic-complete.

---

## 1. Immediate doc hygiene

| # | Item | Status |
|---|---|---|
| D1 | Foundation §0 Phase 4 = ARB-B closed | ✅ Done |
| D2 | Supersession banners on readiness / pre-build ARB / consolidated issues | ✅ Done (this pass) |
| D3 | P4 design+spec marked as-built / ratified by exit ARB §2 | ✅ Done (this pass) |
| D4 | Testing ladder hermetic bar **128 → 130** | ✅ Done (this pass) |
| D5 | Exit ARB YAML + Option B wording = Phase 5 may open + carry-forward | ✅ Done (this pass) |
| D6 | Build brief waived / replaced by exit ARB + progress | ✅ Done (this pass) |
| D7 | Foundation “Phase 4+ catalogue” wording for retrieval/MCP → point here | ✅ Done (this pass) |

---

## 2. Phase 5 — Desktop-owns-state + SIL cutover + Decision B honesty

**Status (2026-08-03):** programme **complete within scope** — see [spark-phase5-progress](spark-phase5-progress.md).
Founder must still sign [exit ARB](../architecture/sil-phase5-exit-arb-2026-08-02.md) (recommend **B**; C3 deferred).

| Gate | Milestone | Closes | Status |
|---|---|---|---|
| **Now** | **P5-M1** Ports & privacy baseline | OAD-P5-4 default; no raw prompts in durable store | ✅ |
| After OAD-P5-1, P5-2 | **P5-M2** Desktop RunStore | **P5-C6**; minimal `SIL_DESKTOP_STORE` **must stay portable** to Desktop Stage 1 catalog | ✅ |
| After M2 | **P5-M3** Desktop SIL process | OAD-P5-1 Ruled B sidecar | ✅ |
| After OAD-P5-3 | **P5-M4** Core strangler matrix | **P5-C7** | ✅ fence; tool-loop mint → Phase 6 |
| After M2 | **P5-M5** Idempotent resume | SIL-BUG-04 | ✅ |
| After M2/M3 | **P5-M6** MemoryPort desktop | SessionDB shrink | ✅ |
| After OAD-P5-5 + GPU | **P5-M7** Live genius + embed/rerank | **P5-C1, C2** | ✅ H200 2026-08-03 |
| After M3 + OCR URL | **P5-M8** Live product OCR | **P5-C3**; keep **P5-C4** | ⏸ deferred |
| After M1–M3 | **P5-M9** Auditor & retention | disk auditor | ✅ |
| After all | **P5-M10** Phase 5 exit gate + exit ARB | C1–C7 disposition | ✅ gate; ARB UNSIGNED |

**Brief:** [spark-phase5-agent-brief](spark-phase5-agent-brief.md) · **Progress:** [spark-phase5-progress](spark-phase5-progress.md)

### 2.1 Build order (as-executed)

Same order as the status table above. All milestones ✅ except **P5-M8** (C3 deferred).

**Hard non-goals inside Phase 5 (design §3):** do **not** replace GBrain citation/bbox substrate; do **not** widen frozen `ApprovalActionKind`.

### 2.2 OADs (all ruled)

| ID | Ruling |
|---|---|
| OAD-P5-4 | **A** — metadata-only durable payloads |
| OAD-P5-1 | **B** — SIL local sidecar |
| OAD-P5-2 | **B** — expire appliance rows; no dual-write |
| OAD-P5-3 | **A** — per-recipe flag matrix |
| OAD-P5-5 | **A** — real gemma required for C1 |

### 2.3 Decision B checklist

| ID | Owner | Done means |
|---|---|---|
| P5-C1 | M7 | Real Gemma answers (not null-probe) |
| P5-C2 | M7 | Resident embed+rerank |
| P5-C3 | M8 | Real product OCR text |
| P5-C4 | Policy | Spark OCR ≠ product OCR |
| P5-C5 | Policy | Free-form DAGs **off** |
| P5-C6 | M2–M3, M6 | Desktop owns SIL durable state |
| P5-C7 | M4 | One turn → one orchestrator |

---

## 3. Phase 6 — Desktop product programme (Stages 0–12)

**Status:** **COMPLETE (win32)** — Stages 0–12 green · [exit ARB](../architecture/sil-phase6-exit-arb-2026-08-03.md) · [progress](spark-phase6-progress.md)  
**Authority:** [desktop-runtime](../architecture/desktop-runtime.md) §29 · [stage0 spike](../architecture/desktop-stage0-spike.md) · [brief](spark-phase6-agent-brief.md)  


| Stage | Deliverable | Maps |
|---|---|---|
| **0** | Platform spike: SQLCipher+WAL+mmap (B2), Sudachi, utilityProcess | Feasibility B2 |
| **1** | Storage + migration + backup/restore; key manager; store schema | B1–B3; compaction rename (B3); plaintext index.db (B5) |
| **2** | Workspace runtime | Isolation |
| **3** | Process model + **desktop arbiter half (F9)** | Cold start / kill; F9 |
| **4** | Documents + ingest + watcher; job lease fencing (F5) | B2 blobs |
| **5** | Index + retrieval (local) | B3; single-writer (F4) |
| **6** | Context + conversation offline | Stateless P3 |
| **7** | MOAT desktop signer + OAuth desktop story (B11) | B6 · B11 |
| **8** | Agent orchestrator flag + Hermes parity; continues P5-C7 / B4 | B4 |
| **9** | MCP broker + local servers | GPU OS MCP left |
| **10** | Plugins | Escape/exfil fail-closed |
| **11** | Offline SM / sync / update / telemetry | Offline SM |
| **12** | Hardening soak + chaos | Fleet |

**Exit:** Stages green **or** founder-waive, including disposition of:

- Feasibility **B2–B6, B11, F4, F5, F9**
- Feasibility **B9** (hibernation / KV on disk) — close, defer with trigger, or waive
- Desktop Criticals **DT-*** from Jul-26 board (close or waive)
- Gate 2 paper re-sign (single-engine / GM-1) if still open on paper

---

## 4. Parallel tracks

| Track | What’s left | Gate / owner |
|---|---|---|
| **M0-b** DGX / arm64 / `sm_121` | Empirical Phase 0 / Phase 2 baseline; residual Phase 0 OQs | [HARDWARE-BLOCKED](spark-m0b-hardware-blocked-2026-08-02.md) |
| **Platform live cutover** | Live `SHINRAI_SPARK_URL` + aliases; GBrain off `:8220` → Spark embed; Core JWT ↔ Spark identity; live E2E | [platform-integration-progress](platform-integration-progress.md) Phase D/I remaining |
| **Platform OCR policy** | Keep Unlimited-OCR product path; Spark OCR optional only | [OCR recommendation](platform-integration-spark-ocr-recommendation.md) · aligns **P5-C4** |
| **Stateless P1 remainder** | Full tmpfs sidecar fleet / eval-load beyond S3-M11 | Foundation §1.2 |
| **GPU OS leftovers** | Continuous batching / CUDA graphs (engine); fuller queue story beyond S3-M3/M4 | Foundation §1.3 |
| **Retrieval quality > baseline** | Eval lift (not SIL P4 incomplete) | Foundation §1.2 P7 / GPU OS P10 |
| **Speech / full doc-understanding kinds** | Product kinds beyond OCR kind-proof | Foundation §5 deferred |
| **Jul-25 residual themes** | Workload classifier paper; load-gen harness; hallucination/retrieval-eval merge gate; durable agent workflows (beyond Stage 9/11) | Foundation §2.1 |
| **Jul-26 Gate 2** | Paper closure single-engine / GM-1 if still open | Foundation §2.2 |
| **Local ANN (feasibility B6)** | Deferred until corpus size demands | Foundation §2.3 — **trigger only** |
| **Feasibility B9** | Hibernation / KV on disk disposition | Phase 6 exit or explicit defer |
| **Factory** | Own product plane | Factory roadmap |
| **Multi-Spark scale-out** | **After** single-box local-first is real — **not** SIL P5-M* | Later programme |

---

## 5. Stateless six blockers → phase ownership

| Blocker | Primary phase | Notes |
|---|---|---|
| B1 Core SQLite → desktop | **Phase 6** Stage 1–3 | Phase 5 only moves **SIL** journal |
| B2 Blob store → desktop | **Phase 6** Stage 4 | |
| B3 GBrain → desktop index | **Phase 6** Stage 5 (+ retrieval quality track) | Embed/rerank compute stays Spark |
| B4 Hermes SessionDB → desktop | **Phase 5** M6 + **Phase 6** Stage 8 | |
| B5 Factory job store → desktop | **Factory** | Out of SIL Phase 5 |
| B6 MOAT_SECRET → desktop signer | **Phase 6** Stage 7 | |

Stateless migration P2–P5 in foundation §1.2 maps onto this table + Phase 6 stages (not a separate silent programme).

---

## 6. Explicitly out / superseded / deferred

| Item | Disposition | Why |
|---|---|---|
| Co-resident Gemma **4B+12B+26B** (esp. BF16) | **Superseded** | GPU OS §1 overrun; Arch Rev §7 / B1 → one LLM (26B). Re-open only via **new OAD** + VRAM proof |
| WS **26B + Qwopus 4B** | Product exception ≠ Spark Phase 5 law | `max_llm_residents==1` |
| Free-form LLM DAGs | **Off** until OAD-P4-4 | **P5-C5** |
| Spark OCR ≡ product OCR | **Forbidden** | **P5-C4** |
| Replace GBrain citation/bbox substrate | **Forbidden in P5** | Design §3 |
| Widen `ApprovalActionKind` | **Forbidden** | Design §3 / moat |
| gRPC dual as P4 claim | **Deferred** | OAD-P4-7 as-built SSE |
| P4 live = Gemma quality | **Forbidden** | Null-probe; honesty **P5-C1** |
| Claiming platform live-proven from hermetic SparkClient only | **Forbidden** | Platform CD |
| Local ANN at current corpus | **Deferred (B6)** | Until corpus demands |
| Speech / full doc-understanding product kinds | **Later** | Foundation §5 |
| Appliance-only SIL as GA default | **Forbidden** | Design §5; M3 flag only |

---

## 7. Suggested calendar order

```text
[Doc hygiene D1–D7 ✅] ──────────────────────────────┐
                                                     │
Phase 5: M1 → (OADs) → M2 → M3 → M4 → M5 → M6        │
              ↘ M7 / M8 (GPU + OCR) → M9 → M10 ──────┼─► Phase 5 exit ARB
                                                     │
Phase 6 Desktop: Stage 0 ║ parallel                  │
         Stages 1–2 unblock P5 store portability     │
         Stages 3–12 after storage stable ───────────┘

M0-b DGX ──────── whenever hardware exists (never blocks P5-M1)
Platform live cutover ── own lane (can parallel M7)
Factory / multi-Spark / speech kinds / ANN ── own lanes
```

---

## 8. Source coverage matrix (audit)

| Source | Mapped to |
|---|---|
| Exit ARB Decision B §4 / §7 C1–C7 | §2.3 |
| Phase 5 design M1–M10 + OADs + §3 non-goals | §2, §6 |
| Foundation §1.1 B1–B6 | §5 |
| Foundation §1.2 P1 remainder, P7 retrieval | §4 |
| Foundation §1.3 GPU OS leftovers | §4 |
| Foundation §1.4 Desktop 0–12 + key/offline | §3 |
| Foundation §2.1 Jul-25 residuals | §4 |
| Foundation §2.2 Gate 2 / DT-* | §3 exit + §4 |
| Foundation §2.3 B9, F9, B6 ANN, B11, F4, F5 | §3 + §4 + §6 |
| Foundation §5 speech kinds, multi-Spark | §4 + §6 |
| Platform integration remaining blockers | §4 |
| M0-b | §4 |
| Doc hygiene | §1 |

---

## 9. Definition of “nothing missed”

An open item from any source in §8 must map to §1–§6. If you find an orphan, add it here in the same change.

---

## 10. Next concrete action

1. **Platform live cutover** — live `SHINRAI_SPARK_URL` + `SHINRAI_EMBED_BACKEND=spark` + JWT identity + E2E ([platform-integration-progress](platform-integration-progress.md) D/I). Hermetic GBrain spark embed mode ✅.
2. **B9 appliance prove** — run `ops/spark-b9-host-preflight.sh` + Spark boot on the GA host (code+preflight shipped; live open).
3. **Retrieval quality** — Spark-side verify/rerank for answer accuracy >31.3% (desktop local half ✅ Stage 5 **50/50** + offline `text_reports` slice **7/7**: doc Recall@5 **0.917** · support **0.85**).
4. Optional: founder countersign Phase 6 exit ARB.

**Related:** [spark-phase6-progress](spark-phase6-progress.md) · [spark-parallel-tracks-2026-08-03](spark-parallel-tracks-2026-08-03.md) · [sil-phase6-exit-arb](../architecture/sil-phase6-exit-arb-2026-08-03.md) · [foundation checklist](../architecture/spark-foundation-status-checklist-2026-08-02.md)
