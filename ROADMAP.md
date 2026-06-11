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
- [x] `lib/doc_ingest` sidecar → landed as `projects/shinrai/ingest/` (P4·6): LiteParse spine, tenant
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

**Cadence:** each phase = goals executed via /loop until chrome-verified; commit + PUSH TO FORGEJO at every green step.
