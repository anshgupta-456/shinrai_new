# SHINRAI REBIRTH ROADMAP — from zero, end to end
> Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
> Written 2026-06-10, hours after the wipe (a rogue AI agent deleted the Mac workspace,
> the WS source trees, every docker image/volume, the models, and every recent backup).
> What survived: the May-19 restic campus snapshot (frozen Shinrai oracle + factory +
> llm-stack + ops), the live factory tree, Codex's last 28-file FE/BE harvest (tar),
> this agent's full project-brain context + memory, and ollama/gemma-code.
> **We rebuild deliberately — better architecture, real datasets, and survivability first.**
>
> ▶ **LIVE STATUS: see `STATUS.md` — AUTHORITATIVE (phase numbering + progress follow STATUS, not this file).**
> ▶ **FACTORY CURRENT ROADMAP: `docs/FACTORY-ROADMAP-2026-07-14.md`.** It supersedes older Factory plans below.
> P0–P4 ✅ DONE (full build ladder) · P5 fixtures ✅ · **P6 LIVE + P7 VERIFIED on public domains (2026-06-11)** ·
> ▶ P8 IN PROGRESS (security✅ load✅ restore-drill✅ OAuth executors✅ → brand engraving + GA hardening).
> NOTE: STATUS renumbered the later phases (ingest/retrieval landed as P4·6–P4·7; P5=real datasets,
> P6=deploy, P7=verify). The sections below keep their original headings as a historical plan.
> Mac home = `~/Desktop/SHINRAI-WS`. Pushed to GitHub jaishy0x/SHINRAI + Forgejo.

## P0 — SALVAGE  ✅ DONE
- [x] Mac workspace = `~/Desktop/SHINRAI-WS` (founder-chosen; the SINGLE project root).
- [x] Secure salvage artifacts on Mac: `salvage/codex-ws-harvest-28files-20260610.tgz` + fixtures.
- [x] Restic restore of snapshot `a52cfe60` (2026-05-19) → WS `/mnt/d/restore-20260519/`
      (frozen Shinrai Production v0.1.0 incl. THE MOAT both-language pair, factory, llm-stack, ops, docs).
- [x] Verify restored moat: `approvals.py` + `agentApprovals.ts` present; run byte-parity locally → 18/18.
- [x] (oracle pushed to Forgejo `shinrai-oracle-20260519`) Pull the frozen tree (or at minimum `moat/`-relevant sources + genius + mcps) to the Mac.
- [x] Copy memory → new project memory dir; leave a redirect in the old one.
- [x] Re-clone hermes-agent (latest) + odysseus + liteparse into research/ (OSS pattern references; old clones wiped).
- [ ] FOUNDER: restic passwords for the two LOCKED repos (`/mnt/f/restic-snapshots`, `/mnt/e/archive/restic`)
      — many snapshots there may include newer source. Check 1Password/notes for the keys.

## P1 — SURVIVABILITY DOCTRINE  ✅ DONE (+ GitHub off-site backup added)
- [x] **On-prem git remote (Forgejo) on the WS** (`http://localhost:3000`, creds exist: `shristyverse-ops`).
      Data dir on D:, nightly restic of it to E: AND F:. EVERY repo pushes here from day 1.
      *Root cause of total loss: no remote existed — git history lived in ONE directory.*
- [x] **3-2-1 backups**: restic campus job (projects + factory + docs + ops + configs) → E: repo + F: repo,
      daily timer + pre-destructive-op hook (`campus-backup.sh` already exists in ops/ — wire a systemd timer).
      Password files: WS `~/.config/restic/password` + Mac `~/Backups/` + founder's password manager.
- [x] **Agent blast-radius rules** (into AGENTS.md §2, enforced by habit + hooks):
      no `rm -rf` / volume-prune / image-prune outside an approved cleanup script;
      every destructive op preceded by a fresh snapshot; archives MOVE to `/mnt/e/archive/<date>/`, never delete.
- [x] Mac↔WS sync = git push/pull via Forgejo + GitHub (origin dual-pushurl) (tar-sync retired except for bulk assets).

## P2 — WS INFRA BRING-UP  ✅ DONE (LLM stack LIVE; single-genius doctrine)
- [x] Drive layout enforced: D:=hot (WSL, docker-data, active models, checkouts, secrets),
      E:=bulk (datasets/corpora, model+project archive, restic DR), F:=snapshots/scratch.
- [x] Docker networks (`llm-stack-net`, `shinrai-net`) ✅. (supabase + cloudflared deferred to P6 product deploy.)
- [x] cloudflared tunnel ✅ LIVE 2026-06-11 (containerized on `shinrai-net`;
      `shinrai.shristyverse.com` / `shinrai-api.shristyverse.com` both 200).
      supabase self-host: deferred — not needed by the current stack (ns-gated SQLite).
- [x] Re-download models (all wiped, archived to E:): **Gemma 4 QAT** 26B-A4B-it-qat-q4_0 GGUF (genius) +
      12B-it-qat-q4_0 + mmproj (multimodal) → `/mnt/d/models/gemma4-qat/`;
      **bge-m3** + **bge-reranker-v2-m3** → `/mnt/d/models/retrieval/`; faster-whisper cache.
      (NO TIERS — one model, permanently; DECISIONS-2026-06-10 #6.)
- [x] llm-stack LIVE: **genius :8003 (26B-A4B QAT+mmproj, SINGLE model)** + embed :8220 + rerank :8221. 26.3/48GB. (12B tier DROPPED.)
- [ ] (P6) SearXNG (deep research) + MinIO as needed.

## P3 — MOAT RESURRECTION  ✅ DONE (rebuilt-from-spec + adversary-hardened)
- [x] Rebuilt HMAC pair from the surviving spec anchor (May-19 oracle pre-dated the moat); HMAC pair (`approvals.py` ⇄ `agentApprovals.ts`),
      separation (`_registry.py` / `skuProfile.ts`). (The old model-tier layer was NOT carried — NO TIERS, DECISIONS #6.)
- [x] `byte_parity_test.mjs` green **20/20** (2 cross-lang vulns found+fixed) + save-generator **6/6** (anchor).
- [x] Oracle preserved as Forgejo repo `shinrai-oracle-20260519` (read-only reference).

## P4 — CORE RE-ARCHITECTURE  ✅ DONE (build ladder complete; P5 next)
> Ladder (DESIGN-V2-SYNTHESIS §3.2): 1 moat✅ · 2 events✅ · 3 BE skeleton✅ · 4 hermes vendor✅ ·
> 5 moat-in-loop✅ (mint-only write tools, mutation-proven A–G + LIVE vs the 26B) ·
> 5b kaizen loop✅ (offline propose-only improvement agent; allow-listed targets; first live run caught the
> claim-without-mint incident → merged `kaizen/20260610-051359`) ·
> 6 ingest(bbox TRUST)✅ BUILT+adversary-hardened (LiteParse spine·ODL tables·PaddleOCR-jpn; Mac 99/99;
>   20 adversarial findings fixed; AGPL-clean image (PDF+text+office/image funnel; gs excluded by
>   --no-install-recommends); **recall gate founder-gated**, see STATUS.md) ·
> **7 GBrain ✅** (degraded-mode RAG first) · **8 FE shell ✅** · **9 TRUST chain ✅** · **10 persona mesh + Education skeleton ✅**
> **P5 fixtures ✅ · P6 deploy ✅ · P7 verify ✅ (STATUS numbering) — current work = P8 → GA**

> **DESIGN OF RECORD: `docs/PRODUCT-DESIGN.md`** (founder vision 2026-06-10): hermes-agent soul ×
> Odysseus skin × persona-mesh agents with visible handover × SOTA on-prem graph-RAG brain.
Founder mandate: treat everything previously built as an OUTLINE. Keep what was proven; redesign the rest.
- [x] **Design doc first** (1 day, not weeks): two products (Corporate ⊥ Education) on one shell;
      typed event bus (AG-UI-aligned, ~42 members — regenerate from knowledge);
      6-pt ns-gated data-plane store pattern (inbox·calendar·files·projects·brain·meetings·grading·exams·approvals·chats);
      **multi-agent handoff designed-in from day 1** (orchestrator ROLE on the one model + visible PLAN frames + peer handoff —
      not bolted onto a frozen genius); HMAC approve-then-send on every write path; Edu⟂Corp at every layer.
- [x] BE: Express+TS, genius-proxy seam kept BUT behind a clean orchestrator interface
      (a seam only — NO second model behind it; ADR-0005 evolved, DECISIONS #6).
- [x] FE: Next.js + Tailwind, the editorial brand (hanko seal + Fraunces/Inter + Zen Old Mincho/Zen Kaku Gothic),
      the proven frontier-UX set rebuilt from knowledge: Activity rail, sources panel, canvas/export,
      composer attachments, chat search/rename/groups, cross-session memory, Projects.
- [x] Apply the Codex harvest (28 files) wherever the new FE/BE matches its shape.

## P5 — DOC-INGEST + RETRIEVAL  ✅ SHIPPED EARLY as STATUS P4·6–P4·7 (regenerated G1–G5)
- [x] `lib/doc_ingest` sidecar → promoted to reusable `services/document-ingest/` (P4·6): LiteParse spine, tenant
      fail-closed, `tables[]` via ODL w/ JVM-timeout+threadpool hardening, PaddleOCR-jpn density-gated OCR.
      **Pixel-cap security fix CLOSED at P4·6 step 4** (per-page budget + PIL MAX_IMAGE_PIXELS).
- [x] G4 rerank post-step (bge-reranker @ :8221 — live contract is llama.cpp `/v1/rerank {documents[]}` →
      `relevance_score`; the pre-wipe `{passages[]}` shape is DEAD).
- [x] G5 hybrid recall: Sudachi JA tokenizer + FTS5 BM25 + dense RRF → rerank (P4·7 GBrain).

## P6 — REAL DATA  ✅ SHIPPED as STATUS P5 (merged main @ 75c08ae)
- [x] License-vetted real fixtures EN+JA + `vet.py` gate + MHLW citation doc; WS E: archive.
      (Deeper corpus growth continues post-GA as an ongoing track.)
- [x] Seed pipelines write through the REAL ingest paths (files→auto-ingest→brain), not direct DB inserts.

## P7 — DEPLOY + VERIFY  ✅ DONE as STATUS P6+P7 (live domains 2026-06-11)
- [x] Compose deploy on the WS; cloudflared ingress; smoke suites green
      (HMAC 20/20+6/6, separation bites non-vacuous both directions, store smokes, contract smokes).
- [x] chrome-devtools full-stack verify on https://shinrai.shristyverse.com: login (corp+edu),
      EN⟂JA, Edu⟂Corp cross-ns 404, `ws-full-verify.sh` 19/19, `ws-product-smoke.sh` ALL GREEN.

## P8 — HARDENING & GA GATES  ▶ IN PROGRESS
- [x] Security pass (dev-login default OFF + tenant allowlist; JWT secret runtime-only; min-32 secrets;
      moat token stripped from SSE).
- [ ] Brand engraving reconciliation (metadata-only on official QAT re-saves — founder-gated).
- [x] 10-concurrent load verify (`ops/ws-load-verify.sh` 10×5: BE p95=9ms, gbrain p95=2393ms, genius p95=1134ms);
      backup/restore DRILL (`ops/ws-restore-drill.sh` — F:+E: byte-identical probe restore).
- [ ] Rotate Cloudflare tunnel token + Google OAuth client secret (both transited chat — see STATUS).
- [ ] FOUNDER: GCP redirect URIs + Connect Google → live mint→approve→Gmail/Calendar smoke (P8·4).

## P9 — AGENTIC DEPTH  ✅ SHIPPED (detail in STATUS.md)
Voice-meetings (ASR→transcript→minutes via moat) · page-agent mesh (clarify · handover-mirror · delegate) ·
memory v2 (semantic) · durable agent runs · genius web research + qwopus fast lane + 🌐 gate · per-user account
isolation · IMAP/SMTP connectivity · headless render lane. Plus (2026-06-15) Option B web-turn fast-lane routing,
deep-research 3-4× speedup, full IMAP verify. Live on the public domains.

## P10 — PRODUCT ELEVATION  ▶ NEXT (founder directive 2026-06-15)
> **Doctrine.** The IDEABOX references the founder named — `RAG/internal-rag` (doc processing) and `KPImindMAP`
> (meetings) — are both **cloud-Gemini** products. SHINRAI is already AHEAD on the axes that matter: 100% on-prem,
> the HMAC approve-then-send moat, bbox-anchored TRUST citations, Sudachi-JA + hybrid RRF + reranker. So we
> **pattern-steal, never lift**, and implement on our on-prem stack — with the **moat as the human-in-the-loop
> substrate** (stronger than their ad-hoc review gates). HARD CONSTRAINTS: no new `ApprovalActionKind` (union frozen
> at 10); every write moat-gated; Edu⟂Corp + on-prem + bilingual preserved; deterministic extractors own bbox (TRUST law).

### P10·A — UI/UX cleanup & elevation
- [ ] **A1 Cruft + consistency:** fix the stale boot marker (`BE/src/app.ts` P4s3→P9); drop dead symbols
      (`unregisterActionExecutor`, `BrainResult.score`, the `CitationVerificationEvent` re-export); module-CSS audit;
      component inventory + a design-token usage lint (the render-loop/`apiOpts` class needs a guard too).
- [ ] **A2 States everywhere:** shared `<EmptyState>`/`<ErrorState>`/`<Skeleton>`; wire grading (no submissions),
      exams (no sources), brain (no results), meetings (transcribing/failed).
- [ ] **A3 Accessibility (WCAG AA):** visible focus rings on glass (incl. dark), fix `--color-muted` contrast,
      full ARIA (email back/hamburger, dock launcher, approval cards), keyboard nav.
- [ ] **A4 Mobile/responsive:** verify+fix grading/exams/files collapse; composer `scrollIntoView` on soft-keyboard; sm/md/lg sweep on all 10 pages.
- [ ] **A5 JA/EN polish:** CJK fallback font stack; Zen glyph-coverage check; i18n hardcoded-string audit; dark-mode sweep on all 10 pages post-recent-changes.
- [ ] **A6 Explainability UX** (internal-rag pattern): "why was this surfaced" reasoning trace in the sources/trace panel.

### P10·B — Citations bounding boxes (the TRUST moat)
- [ ] **B1 Accuracy eval:** IoU harness vs annotated originals + render-verified golden overlays per parser as the
      regression gate. (FOUNDER: unblock the JDocQA PDF zip, or approve an alternative annotated set.)
- [ ] **B2 Office-format rectangles** (the real gap): bbox against the CONVERTED PDF (LO→PDF is already what we render)
      instead of dropping coords — so DOCX/XLSX/PPTX citations get real highlight rectangles, not page-number-only.
- [ ] **B3 Evidence everywhere:** a shared `<EvidencePanel>`; add to email/calendar/meetings/grading docks (today only assistant+brain).
- [ ] **B4 Edge cases:** hallucinated-ref + duplicate-ref UI signals; multi-page navigation polish.
- [ ] **B5 (stretch) reverse highlight:** click a rectangle → highlight the matching citation in the answer.

### P10·C — Doc processing → internal-RAG grade (on-prem)
- [x] **C1 Query rewriting / multi-query expansion** on the fast lane (JA paraphrase + synonym + EN cross-lingual)
      BEFORE retrieval — built + deployed + **measured 2026-06-15 → NO recall lift on JDocQA (slight regression, ~8×
      latency); DEFAULT OFF** (opt-in `SHINRAI_MULTIQUERY=1`). The reranker already does the semantic matching on our
      reranker-strong JA corpus, so equal-weight RRF dilutes the strong original. Revisit only on a genuinely
      cross-lingual / lexical-gap corpus + with variant-tail-only augmentation. (evals/c1_recall_eval.py, AGENTS §0.)
- [ ] **C2 Retrieval explainability + title-dedup:** reasoning trace (dense/BM25/rerank applied) on GBrain results;
      collapse multilingual title variants before top-K.
- [ ] **C3 Knowledge-approval gate:** ingested docs land PENDING; a human approves before they enter retrieval
      (a governance flag on the document — NOT a frozen-union mint kind).
- [ ] **C4 Structured per-doctype metadata extraction** (proposal/contract/invoice/lease → typed fields, offline) → files + search.
- [ ] **C5 Eval harness elevation:** multi-axis quality (recall@k · citation IoU · hallucination · latency) over the
      real corpus + recorded baselines + regression gate; makes the recall-threshold recalibration data-driven (founder-gated decision).

### P10·D — Meetings → KPImindMAP grade (on-prem + moat)
- [ ] **D1 Diarization unblock** (FOUNDER: hf.token at WS `~/.shinrai/hf.token`) → speaker labels in transcript + minutes.
- [ ] **D2 Multi-stage moat workflow:** transcript-review → minutes-review → action proposals, EACH mint→approve
      (KPImindMAP's review gates, on our stronger moat).
- [ ] **D3 Structured minutes schema:** summary + sections[] + decisions[] + action_items[] (JSON) with confidence +
      evidence-quote (the transcript span) per extracted item.
- [ ] **D4 Meetings as an action engine:** action_items → mint `task_create`; decisions → records; follow-ups →
      `calendar_create_event` — ALL EXISTING frozen kinds (no widening). Meetings stop being a dead-end transcript.
- [ ] **D5 Meeting context:** surface attendees + location (from the calendar event); pre-meeting brief (genius
      searches brain/email for prior context); agenda.
- [ ] **D6 UX:** transcribing/failed states, upload progress + cancel, format guidance + clear error feedback, workspace timeline.
- [ ] **D7 ASR eval baseline:** a small JA meeting corpus + CER gate (regression detection).
- [ ] **D8 Meeting templates/masters** (reusable meeting types + default attendees) — KPImindMAP's masters pattern.

### P10·E — DATA LAYER / DB ARCHITECTURE  ✅ DECIDED: STAY SQLITE (deep-research 2026-06-15)
- [x] **E1 DECIDED — STAY ON SQLITE** (Core BE better-sqlite3 + GBrain one-SQLite-per-(tenant×product)).
      `/deep-research` (109 agents, 26 sources, 25 claims adversarially verified — it KILLED the main
      pro-Postgres claims 0-3): at our scale (~thousands of vectors/ns) SQLite brute-force = exact recall;
      file-per-ns = the strongest Edu⟂Corp primitive + simplest restic unit; embedded = zero daemon for
      air-gapped boxes (pgvector's own rule cedes "edge" to embedded SQLite); JA-FTS already solved
      (Sudachi+FTS5). NO migration. Memory: `db-architecture-decision-2026-06-15`.
- [x] **E2a Hardening** — GBrain nsstore gains `busy_timeout=5000` (Core BE already had WAL+busy_timeout);
      single-writer is the one real ceiling, made contend-then-wait. WAL + foreign_keys on both.
- [ ] **E2b Empirical gate (the open question)** — write-contention at the ~100-user upper end was NOT
      benchmarked; extend `ops/ws-load-verify.sh` to measure SQLite write latency / SQLITE_BUSY under a
      realistic write mix (emails/approvals/agent-run inserts) before declaring safe at the top of the range.
- [ ] **E2c Escape hatch (per-deployment, only if a client outgrows single-writer)** — consolidated Postgres
      + pgvector + pg_search(BM25) + PGroonga/Lindera(CJK), **schema-per-ns** (NOT row-level tenant_id — that
      pgvector-HNSW-filter claim was refuted 0-3). bge-m3 already self-hosted → no re-embed. Documented, not built.

### P10·F — SURVIVABILITY + MEMORY + SELF-LEARNING (deep-research 2026-06-15; memory `survivability-memory-learning-2026-06-15`)
- [ ] **F1 (CRITICAL) crash-consistent SQLite backup.** Naive restic-snapshot of a LIVE WAL `.db` is NOT
      crash-consistent (a commit can live only in `-wal` → torn/corrupt restore). Fix: WAL-checkpoint + online
      `.backup`/`sqlite3_rsync` before the restic snapshot, OR **Litestream** continuous replication to a LOCAL
      separate volume (file/sftp/NAS — ZERO cloud) for point-in-time recovery between daily snapshots. Per Core-BE
      DB + per-(tenant×product) GBrain DB. (VACUUM INTO as crash-consistent was REFUTED — don't rely on it.)
- [ ] **F2 ransomware/accidental-delete defense at the filesystem layer** (air-gapped = no cloud object-lock):
      append-only/immutable `chattr +a/+i` / ZFS read-only snapshots / WORM-or-removable for one restic copy +
      AUTOMATE the monthly restore-drill. (The direct 2026-06-10-wipe lesson.)
- [ ] **F3 memory SOTA patterns** (in the ns-gated SQLite, same backup unit): importance-weighted adaptive
      forgetting/decay (FadeMem) · LLM-guided conflict resolution (compatible/contradictory/subsumes + temporal
      suppression) when facts change · append-only bitemporal audit trail (TOKI — preserve superseded facts) ·
      pre-consolidation write-validation gate (SSGM — never commit memory passively). Edu⟂Corp zero-leak preserved.
- [ ] **F4 safe self-learning** (research VALIDATED the propose-only kaizen doctrine; autonomous self-evolution =
      "misevolution" → weight/scaffolding self-rewrite stays REJECTED): add memory-resident, no-weight, human-gated
      techniques — Reflexion-style verbal self-reflection stored in memory + an OFFLINE distilled experience/skill
      library (RAG-over-past-approved-solutions); every change a kaizen branch a human merges.

### P11 — DEFERRED / EVAL-GATED
- [ ] Graph-RAG / entity-relation + `section_path` hierarchy (only if it lifts the P10·C baseline).
- [ ] Vision-assist OCR (await upstream per-request thinking budget).
- [ ] PII-masking defense-in-depth on web egress (internal-rag pattern; tenant data never hits cloud, so this is hardening not a gap).

### FACTORY SKU — sketch → parametric CAD → quote (manufacturing vertical)

> **Detail:** `projects/shinrai/factory/docs/ROADMAP.md` (authoritative for FACTORY phases).
> **Founder deck:** `Shinrai-Factory/SHINRAI_Secure_Local_AI_JP.pdf` · `Shinrai_Secure_Local_AI_EN.pptx`.
> End-to-end highway: scan/email → AI read → **CAD** → past-quote match → moat-gated send.

- [x] **F0 P0–P3 kernel + vision + genius skill** — SketchIR, OpenSCAD emit, hybrid OCR+26B vision,
      `cad_extraction.md` think→verify→act→reverify, soft/hard clarify, AIテストデータ eval harness (2026-07-03).
- [ ] **F1 P4 handwriting harness** — annotations (notes/corrections) + Factory assistant chat verify loop. **▶ Codex claimed 2026-07-03**
- [ ] **F2 P5 geometry** — polygon L-profiles, multi-hole patterns, honest bend/sheet-metal clarify.
- [x] **F3 P6 sketch cockpit** — polygon/revolve clarify panel, tolerance contrast, draft preview while review (2026-07-03).
- [ ] **F4 P7 Fugu orchestrator** — Conductor-style factory job DAG (Worker plan / Thinker read / kernel act).
- [ ] **F5 P8 CAD Worker eval** — on-prem CAD-Coder / Qwen-VL-OpenSCAD / C3D-v0 → SketchIR behind verify;
      CadQuery/build123d + STEP export path; `adapters/compile_verify.py` scaffold ✅.
- [ ] **F6 P9–P10 email highway + quote RAG** — UC①② from founder deck; moat-gated quote send (FE partial).

**Recommended order** (quick wins + founder-unblocks first): D1 + B1 (founder) → C1 (recall lever) → A2 + A3
(states + a11y) → B2 (office rectangles) → D2–D4 (meeting action-engine) → C2–C5 → D5–D8 → A4–A6 → P11.

**Cadence:** each phase = goals executed via /loop until chrome-verified; commit + PUSH TO FORGEJO at every green step.
