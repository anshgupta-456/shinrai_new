# SHINRAI REBIRTH ROADMAP — from zero, end to end
> Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
> Written 2026-06-10, hours after the wipe (a rogue AI agent deleted the Mac workspace,
> the WS source trees, every docker image/volume, the models, and every recent backup).
> What survived: the May-19 restic campus snapshot (frozen Shinrai oracle + factory +
> llm-stack + ops), the live factory tree, Codex's last 28-file FE/BE harvest (tar),
> this agent's full project-brain context + memory, and ollama/gemma-code.
> **We rebuild deliberately — better architecture, real datasets, and survivability first.**

## P0 — SALVAGE (now; nothing else until this is locked)
- [x] New Mac workspace `~/Projects/shristyverse/` (TCC-safe; Desktop is fragile).
- [x] Secure salvage artifacts on Mac: `salvage/codex-ws-harvest-28files-20260610.tgz` + fixtures.
- [~] Restic restore of snapshot `a52cfe60` (2026-05-19) → WS `/mnt/d/restore-20260519/`
      (frozen Shinrai Production v0.1.0 incl. THE MOAT both-language pair, factory, llm-stack, ops, docs).
- [ ] Verify restored moat: `approvals.py` + `agentApprovals.ts` present; run byte-parity locally → 18/18.
- [ ] Pull the frozen tree (or at minimum `moat/`-relevant sources + genius + mcps) to the Mac.
- [ ] Copy memory → new project memory dir; leave a redirect in the old one.
- [ ] Re-clone hermes-agent (latest) + odysseus into research/ (OSS pattern references; old clones wiped).
- [ ] FOUNDER: restic passwords for the two LOCKED repos (`/mnt/f/restic-snapshots`, `/mnt/e/archive/restic`)
      — many snapshots there may include newer source. Check 1Password/notes for the keys.

## P1 — SURVIVABILITY DOCTRINE (before any product code — the lesson of 2026-06-10)
- [ ] **On-prem git remote (Forgejo) on the WS** (`http://localhost:3000`, creds exist: `shristyverse-ops`).
      Data dir on D:, nightly restic of it to E: AND F:. EVERY repo pushes here from day 1.
      *Root cause of total loss: no remote existed — git history lived in ONE directory.*
- [ ] **3-2-1 backups**: restic campus job (projects + factory + docs + ops + configs) → E: repo + F: repo,
      daily timer + pre-destructive-op hook (`campus-backup.sh` already exists in ops/ — wire a systemd timer).
      Password files: WS `~/.config/restic/password` + Mac `~/Backups/` + founder's password manager.
- [ ] **Agent blast-radius rules** (into AGENTS.md §2, enforced by habit + hooks):
      no `rm -rf` / volume-prune / image-prune outside an approved cleanup script;
      every destructive op preceded by a fresh snapshot; archives MOVE to `/mnt/e/archive/<date>/`, never delete.
- [ ] Mac↔WS sync becomes **git push/pull via Forgejo** (tar-sync retired except for bulk assets).

## P2 — WS INFRA BRING-UP (clean, per ARCHITECTURE.md drive doctrine)
- [ ] Drive layout enforced: D:=hot (WSL, docker-data, active models, checkouts, secrets),
      E:=bulk (datasets/corpora, model+project archive, restic DR), F:=snapshots/scratch.
- [ ] Docker networks (`llm-stack-net`, `shinrai-net`) + supabase self-host + cloudflared tunnel
      (`shinrai.shristyverse.com` / `shinrai-api.shristyverse.com`) re-provisioned.
- [ ] Re-download models (all wiped): **Gemma 4 QAT** 26B-A4B-it-qat-q4_0 GGUF (genius) +
      12B-it-qat-q4_0 + mmproj (multimodal) → `/mnt/d/models/gemma4-qat/`;
      **bge-m3** + **bge-reranker-v2-m3** → `/mnt/d/models/retrieval/`; faster-whisper cache.
      (LFM2.5-8B-A1B fast/orchestrator tier: still founder-gated, quant TBD — design the slot now.)
- [ ] llm-stack compose up: genius :8003, multimodal :8092, embed :8220, rerank :8221 (restored from snapshot).
- [ ] SearXNG (deep research) + MinIO as needed.

## P3 — MOAT RESURRECTION (byte-intact carry from the restored oracle — NEVER rewrite)
- [ ] Extract from the frozen oracle: HMAC pair (`approvals.py` ⇄ `agentApprovals.ts`),
      separation (`_registry.py` / `skuProfile.ts`), model-tier layer (`transport.py`/`tiers.py`).
- [ ] `byte_parity_test.mjs` green 18/18 + the save-generator gate 6/6 (in the Codex harvest tar).
- [ ] Frozen tree re-frozen as the parity oracle at `products/shinrai-frozen-oracle/` (read-only, own repo, pushed to Forgejo).

## P4 — CORE RE-ARCHITECTURE (the opportunity: outline → designed system)
> **DESIGN OF RECORD: `docs/PRODUCT-DESIGN.md`** (founder vision 2026-06-10): hermes-agent soul ×
> Odysseus skin × persona-mesh agents with visible handover × SOTA on-prem graph-RAG brain.
Founder mandate: treat everything previously built as an OUTLINE. Keep what was proven; redesign the rest.
- [ ] **Design doc first** (1 day, not weeks): two products (Corporate ⊥ Education) on one shell;
      typed event bus (AG-UI-aligned, ~42 members — regenerate from knowledge);
      6-pt ns-gated data-plane store pattern (inbox·calendar·files·projects·brain·meetings·grading·exams·approvals·chats);
      **multi-agent handoff designed-in from day 1** (orchestrator tier + visible PLAN frames + peer handoff —
      not bolted onto a frozen genius); HMAC approve-then-send on every write path; Edu⟂Corp at every layer.
- [ ] BE: Express+TS, genius-proxy seam kept BUT behind a clean orchestrator interface so the
      LFM2.5-orchestrator can replace it without surgery (ADR-0005 evolved).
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
