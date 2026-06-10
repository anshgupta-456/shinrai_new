# SHINRAI REBIRTH ROADMAP — from zero, end to end
> Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
> Written 2026-06-10, hours after the wipe (a rogue AI agent deleted the Mac workspace,
> the WS source trees, every docker image/volume, the models, and every recent backup).
> What survived: the May-19 restic campus snapshot (frozen Shinrai oracle + factory +
> llm-stack + ops), the live factory tree, Codex's last 28-file FE/BE harvest (tar),
> this agent's full project-brain context + memory, and ollama/gemma-code.
> **We rebuild deliberately — better architecture, real datasets, and survivability first.**
>
> ▶ **LIVE STATUS: see `STATUS.md`.** P0–P3 ✅ DONE · P2 LLM stack LIVE (single-genius) · P4 build ladder IN PROGRESS
> (moat✅ events✅ BE✅ → next = hermes vendor). Mac home = `~/Desktop/SHINRAI-WS`. Pushed to GitHub jaishy0x/SHINRAI + Forgejo.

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
- [ ] (P6) supabase self-host + cloudflared tunnel
      (`shinrai.shristyverse.com` / `shinrai-api.shristyverse.com`) re-provisioned.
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
> **← NEXT: P5 real datasets**

> **DESIGN OF RECORD: `docs/PRODUCT-DESIGN.md`** (founder vision 2026-06-10): hermes-agent soul ×
> Odysseus skin × persona-mesh agents with visible handover × SOTA on-prem graph-RAG brain.
Founder mandate: treat everything previously built as an OUTLINE. Keep what was proven; redesign the rest.
- [ ] **Design doc first** (1 day, not weeks): two products (Corporate ⊥ Education) on one shell;
      typed event bus (AG-UI-aligned, ~42 members — regenerate from knowledge);
      6-pt ns-gated data-plane store pattern (inbox·calendar·files·projects·brain·meetings·grading·exams·approvals·chats);
      **multi-agent handoff designed-in from day 1** (orchestrator ROLE on the one model + visible PLAN frames + peer handoff —
      not bolted onto a frozen genius); HMAC approve-then-send on every write path; Edu⟂Corp at every layer.
- [ ] BE: Express+TS, genius-proxy seam kept BUT behind a clean orchestrator interface
      (a seam only — NO second model behind it; ADR-0005 evolved, DECISIONS #6).
- [ ] FE: Next.js + Tailwind, the editorial brand (hanko seal + Fraunces/Inter + Zen Old Mincho/Zen Kaku Gothic),
      the proven frontier-UX set rebuilt from knowledge: Activity rail, sources panel, canvas/export,
      composer attachments, chat search/rename/groups, cross-session memory, Projects.
- [ ] Apply the Codex harvest (28 files) wherever the new FE/BE matches its shape.

## P5 — DOC-INGEST + RETRIEVAL (regenerate G1–G5; the code lives in this agent's context/memory)
- [ ] `lib/doc_ingest` sidecar: parse+JA-chunk, tenant fail-closed, `tables[]` (G1),
      ODL layout adapter w/ JVM-timeout+threadpool hardening (G2),
      PaddleOCR-jpn density-gated OCR (G3, **+ the open security fix: per-page pixel-cap on rasterization
      + PIL MAX_IMAGE_PIXELS** — flagged HIGH by review, fix at rebuild).
- [ ] G4 rerank post-step (bge-reranker @ :8221 — contract already verified: POST /rerank {query,passages,top_n}).
- [ ] G5 hybrid recall: JA tokenizer + RRF.

## P6 — REAL DATA (founder mandate: NO demo data)
- [ ] License-vetted real internet datasets EN+JA for BOTH products: docs (gov white papers, e-Gov, PPC),
      emails, calendars, meeting audio+transcripts, knowledge corpora — every format incl. voice.
      Staging at WS `/mnt/e/ai/datasets/shinrai/`.
- [ ] Seed pipelines write through the REAL ingest paths (files→auto-ingest→brain), not direct DB inserts.

## P7 — DEPLOY + VERIFY (the standing rule)
- [ ] Compose deploy on the WS; cloudflared ingress; smoke suites green
      (HMAC 18/18+6/6, separation bites non-vacuous both directions, store smokes, contract smokes).
- [ ] chrome-devtools full-stack verify on https://shinrai.shristyverse.com: every cockpit,
      EN⟂JA zero leakage, moat mint→approve→land live, Edu⟂Corp bidirectional, console clean.

## P8 — HARDENING & GA GATES
- [ ] Security pass (SSRF guard, prompt-injection fences, token-at-rest, RLS).
- [ ] Brand engraving reconciliation (metadata-only on official QAT re-saves — founder-gated).
- [ ] 10-concurrent load verify; backup/restore DRILL (restore a snapshot to prove the loop works).

**Cadence:** each phase = goals executed via /loop until chrome-verified; commit + PUSH TO FORGEJO at every green step.
