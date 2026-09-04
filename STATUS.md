# STATUS — SHINRAI rebuild · one-glance current state
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · last updated 2026-07-14
> **Read this first on resume.** Deep detail: AGENTS.md §0. Plan: ROADMAP.md.

## Where we are
**▶ 2026-09-05 FACTORY CAD — EVERY RECORDED CORPUS FAILURE HAS A CODE-SIDE ANSWER; PHASE 0 (THE BOX RUN) IS THE GATE.**
Plan and architecture: `docs/factory/CAD-ARCHITECTURE-PLAN-2026-09-05.md` (evidence-first, kernel-owned).
Built this day, source-verified, each gated + recorded per job, none measured on the box (unreachable):
feature cap · JSON-schema grammar on the VLM · merge orientation · per-view crops (off) · extent bound by
dimension bands · callout re-read reader (off) · v2 taught to the model + pattern expansion · exact ink from
vector PDFs · raster ink lane (thick-line faces → outline polygon, dimension lines → spans + mm/px, holes at
scale, side-view depth) · multi-part sheets located and cropped · best-of-N by silhouette (off) · per-job switch
overrides + `eval/phase0_ab.py`.
Gates: kernel 617/1 (pre-existing), vision 364/1 (pre-existing), api 10/0, eval 42/0.
**NEXT:** on the box, `FACTORY_ALLOW_SWITCH_OVERRIDES=1` on the API, then
`python projects/shinrai/factory/eval/phase0_ab.py --pairs <stl folder> --jobs-dir <FACTORY_DATA_DIR>` — the
report reads the records (grammar enforced? crops? binding? IoU distribution) and decides every default.
Full ledger: `docs/factory/STL-RESCORE-2026-09-04.md` addenda 1–11.

**▶ 2026-07-14 FACTORY ACCEPTED MAINLINE ASSEMBLED; SOURCE-VERIFIED, NOT YET DEPLOYED.**
The clean Open Design baseline plus accepted immutable mail intake, client/project catalog, human-confirmed routing,
OS-like filing, and crash-atomic promotion are integrated. Local gates pass: Factory Python 72/72, deployment/helper
Node 13/13, operator 6/6, focused Core auth, project layout, Bash syntax, exact-pin patch reconstruction, and diff checks.
The release does not claim active GBrain indexing, page understanding, deterministic CAD, quotation, live-provider
qualification, or canonical WS/browser acceptance. Approval, release-hardening, CI, and the incompatible standalone
evidence fork remain unmerged until their recorded findings are closed. Current scope and ordered gates:
`docs/FACTORY-ROADMAP-2026-07-14.md`.

**▶ 2026-07-13 CORE AUTH P1 FOLLOW-UP BUILT; SOURCE-VERIFIED, NOT DEPLOYED.**
The bootstrap password is now an operator-owned bounded `0600` regular, non-symlink file mounted read-only only into
`core-be`; environment and rendered Compose carry only its in-container path. The deploy validates `product.env`, the
secret file, and trusted parents before sourcing, then starts runtime children from an explicit nonsecret allowlist.
Password sessions bind a durable per-user auth version; disable or actual rotation revokes old login/switch tokens,
while an unchanged restart preserves them. Signup remains retired, EN/JA remain login-only, and Corporate/Education
memberships remain distinct. Draft PR #25 is still blocked on canonical WS deploy/migration/rotation replay, live
container inspection, and browser proof. This source lane must not deploy or merge.

**▶ 2026-07-13 FACTORY CLEAN BASELINE CANDIDATE FOR ISSUE #17; NOT DEPLOYED.**
This branch reconstructs Phase 1 from exact `origin/main` `db268ec29320efb7ed2e71b2e8f8c2ba0393cea5`, using
PR #4 head `aeafddfc6b9fa086b81b2380f35ca1a0038b0ba8` only as a file-level reference. Factory is the unmodified
`nexu-io/open-design` submodule at `projects/Factory`, pinned to
`4567a0d57557b29eb79ef1f7a40826f2b801d982` (`0.14.2`, Apache-2.0), plus the bounded Phase-1 edition and isolated
deployment. The old Factory Core namespace is retired; Corporate and Education remain on Core. PR #5/#6 mail and
routing work is absent. The original 2026-07-12 live proof belongs to the reference SHA, not this reconstruction.
All older Factory sections below are historical and superseded.
The issue #22 fail-closed correction removes the same-UID signer key, chat-confirmation persistence, and the 3D concept
skill/UI. The active baseline has three workflows only: Drawing review, Design workspace, and Engineering review. Every
source-page review remains editable and non-manufacturing; downstream concepts and human authorization stay blocked until
an isolated signer binds the human action to complete source/evidence identity.
**NEXT:** Hubble reruns the architecture gate on the draft replacement PR. The parent Guru/PM alone owns integration,
deployment, and merge; this reconstruction lane must not deploy or merge.

**▶ 2026-07-10 DOCUMENT-FIRST RAG EVOLUTION (Stages 1–6 BUILT; local gates green, WS recall gate pending).**
Evolved (not rebuilt) the document ingestion + retrieval path per docs/DOCUMENT-RAG-EVOLUTION-PLAN.md, additive at every
layer: **native document router** (docx/xlsx/csv/md → native parsers; PDF/images/pptx → LiteParse fallback verbatim) →
**deterministic section tree** (heading hierarchy, `section_path`, NO LLM, no bbox) → **structure-aware chunking**
(never cross a heading / split a table; no structure ⇒ `chunk_parsed` VERBATIM) → **GBrain `sections` table + nullable
`chunks.section_id`** (idempotent additive migration; separation preserved) → **section-aware retrieval** (section scope,
parent expansion, dedup, `min_score` threshold, honest abstention — all opt-in on the UNCHANGED RRF→rerank) →
**`groundInBrain` section context** (section_path per excerpt + opt-in parent expansion; **AnswerCitation UNTOUCHED**).
Sacred invariants intact: on-prem, zero-LLM-at-query-time, namespace isolation, citation TRUST, deterministic bbox,
existing API contracts. **Local gates GREEN:** ingest pytest **542**, brain pytest **585** (+ separation 6/6), BE `tsc`
clean + brainClient unit 59/59 + new sectionGrounding 8/8 + brain-grounding smoke 6/6 (only Windows-dev-box sqlite-EBUSY /
`/bin/sleep` / `mode==0o700` fail — pass on the Linux WS). **NEXT:** on the WS run `testdata/evals/docfirst_regression_eval.py
--skip-ingest` (JDocQA, needs sidecar + GBrain + embed/rerank/OCR) — must be GREEN (≥ hit@1 0.85 / hit@4 0.933 / hit@8 0.967)
before `SHINRAI_BRAIN_MIN_SCORE` / `SHINRAI_BRAIN_PARENT_EXPANSION` are defaulted ON; then deploy + push both remotes.

Rebuilding SHINRAI from zero after the 2026-06-10 wipe — **better than before**: clean architecture,
survivability-first, one max-squeezed model, adversarially-verified at every layer.

**P4 build ladder steps 7–10 SHIPPED on main** (GBrain · FE shell · TRUST verifier · persona mesh skeleton).
**P5 MERGED to `main` @ `75c08ae`. P6 LIVE · P7 VERIFIED on public domains (2026-06-11).**
**▶ P10 — PRODUCT ELEVATION IN PROGRESS** (founder directive 2026-06-15; full plan `ROADMAP.md` P10/P11 +
memory `p10-elevation-plan-2026-06-15`). 4 tracks: **A** UI/UX · **B** bbox-everywhere · **C** doc→internal-rag · **D** meetings→KPImindMAP.

**▶ 2026-06-16 — P10·A UI/UX ELEVATION (dual-agent: Cursor=FE, Claude=BE+verify; @ `c01b756`).** Founder-directed
"make the UI a genius 100B product, you verify + drive Cursor." Shipped + chrome-verified LIVE on the public domain,
each slice = static-review → deploy-as-patch → live-verify → commit → push → align WS:
- ✅ **Slice 1** Assistant conversation surface (stream caret · thinking shimmer · [n] citation chips w/ focus+press+trust-hover · class-driven trust badge · inline-retry error · page-shaped evidence skeleton · md typography). `440e79e`
- ✅ **Slice 2** Composer + first-contact + **client-side thinking duration** ("Thought for **Ns**" — was never populated; now timed FE-side). `449459b`
- ✅ **Slice 3** Email cockpit (keyboard j/k/↑↓/Enter/Esc nav · client-side in-list search · token triage pills · reader typography; sandbox/CSP UNTOUCHED). `98d5a76` — ⚠ interactions static+build-verified only (demo tenant has no mailbox).
- ✅ **Slice 4 + 4.5** Approvals **hanko trust moment** (real 信 seal · per-action-kind consequence clarity · relative expiry · focus-only keyboard) + error-display (maps reason codes → "Connect a mailbox" + link, never dumps raw body). `f6e1def`+`9aa33a2`
- ✅ **Slice 5** Education grading cockpit (submissions list+status · grade-record card w/ score+rubric+feedback · "Awaiting your seal"). **Full moat loop verified LIVE e2e for the first time**: grade draft → seal-approve → committed record. `c01b756`
- ✅ **BE moat-UX fix** (`c5897dc`, my lane): approve precondition failures (no mailbox) → **422+reason + release-to-pending**, not a Cloudflare-masked 502. Live-caught during Slice-4 verify; live-re-verified. Gates green (moat 204/204 · byte-parity 20/20 · record-exec 10/10). Memory: `moat-approve-error-semantics-2026-06-16`.
- 🔎 **FOUNDER DECISIONS open:** (a) moat-loop `Mutant D/D'` RED = web-research/render lane imports `urllib`/`socket` in the agent process vs the I/O-sink AST guard (recommend: sanction as a documented egress exception + exclude test files — see chat); (b) Email/Calendar live-pass needs a throwaway IMAP app-password; (c) Slice-2 thinking-duration + all interactions verified, but Email-interactions await a mailbox.
**SLICES 1–8 SHIPPED + LIVE-VERIFIED** (Assistant · Email[static] · Approvals+4.5 · Grading · Brain · Files · Exams[structure]) @ thru `14df062`.
- ✅ **P10·F1 crash-consistent SQLite backup SHIPPED + restore-verified e2e** (`30eb181`, CRITICAL). `ops/ws-sqlite-consistent-backup.sh`:
  online `.backup` of every live DB (Core-BE + 18 GBrain ns + Forgejo) → integrity-verified staging → restic. Closed TWO gaps:
  (1) WAL crash-consistency (a 4.2MB -wal would've restored corrupt); (2) the **product DBs were in NO backup at all** (docker
  volumes weren't in campus-backup paths). Wired into `campus-backup.sh` (daily 03:30). **PROVEN: restore core-be → integrity=ok,
  chat_turns=77.** Memory `moat-approve-error-semantics-2026-06-16` + survivability memory.
**NEXT non-FE:** P10·F1b Litestream (continuous, seconds-RPO) · F2 fs-immutability + automated restore-drills · **Mutant D/D' web-lane
doctrine call** (RED gate). **NEXT FE (gated):** Email/Calendar interactions need a mailbox cred set in WS `~/.shinrai/product.env`.

**DONE prior session (C1):**
- ✅ **A1** cruft cleanup (boot marker + verified-dead fn; `ce8f109`).
- ✅ **D1 diarization LIVE** — switched HF-gated pyannote → NON-gated sherpa-onnx (pyannote-seg-3.0 MIT + 3D-Speaker
  Apache, CPU). The founder's HF-access token blocker is DISSOLVED (no token ever needed). 2-speaker test clean. (`7780c2e`)
- ✅ **B1 bbox IoU harness** on DocLayNet-v1.2 (commercial-clean; JDocQA-zip 403 sidestepped). First baseline: **miss@0=3.7%**
  (96.3% land correctly), hit@0.9 0.36 / hit@0.5 0.465; median 0.157 is a region-vs-cell granularity artifact (we extract finer
  than GT). Reusable regression gate. (`5058ffc`)
- 🔑 **HF token** saved on WS (`~/.shinrai/hf.token` 0600 + product.env; never in git) — dev@shristyverse.com, verified.
- ✅ **P10·E DB DECISION: STAY SQLITE** (deep-research-verified, 109 agents; killed the pro-Postgres claims) +
  GBrain `busy_timeout` hardening. Recorded in AGENTS §4 + memory `db-architecture-decision-2026-06-15`. (`ae357c0`)
- ✅ **A2 + UI/UX live-audit fixes — all 7 chrome-VERIFIED on the live app** (`d276d2a`+`d23b255`): brain EmptyState ·
  OAuth setup-dump collapsed off end-user pages (HIGH) · Meetings un-gated from Google (HIGH) · dup-label · JA nav メール ·
  "1 chunk" plural · stray Settings link removed. (Deferred UI: dark-mode header gradient · JA `/suggest` chips locale — BE.)
- ✅ **Functional UI walkthrough (both products) — app SOLID** (everything works, Edu⟂Corp zero-leak, moat lifecycle).
  Fixed: calendar 502→honest-empty (`ecd6e31`, verified live) · assistant orphaned-run "Thinking…" idle-guard (`78e5ceb`).
- ✅/❌ **C1 query-rewrite recall lever — DEPLOYED + MEASURED → NO LIFT, default OFF** (`79cfabc` built; eval 2026-06-15).
  Multi-query @ groundInBrain → qwopus rewrite → RRF-merge, fail-soft. Deployed live (core-be @ `44348f9`), then ran
  `evals/c1_recall_eval.py` on JDocQA: baseline hit@1 0.70/@4 0.70/@8 0.75 → multi-query 0.65/0.667/0.733 (**regressed**,
  Δ −0.05/−0.033/−0.017; ≈neutral even w/ original×3 weighted RRF) for **~8× latency** (169s vs 22s/60q). On a
  monolingual-JA reranker-strong corpus the variants only dilute the strong original signal. **→ flipped default OFF
  (opt-in `SHINRAI_MULTIQUERY=1`); code kept fail-soft for a future genuinely-cross-lingual corpus.** Recorded in
  testdata/evals/README.md + AGENTS §4.
- ✅ **FastContext-1.0-4B-SFT evaluated** (`e88cb64`, AGENTS §4) — no product fit; optional kaizen/forge dev-loop.
- ✅ **P10·F survivability deep-research** (`7ca01e2`, memory `survivability-memory-learning-2026-06-15`): 🚨 F1 CRITICAL —
  restic-of-live-WAL-SQLite NOT crash-consistent → add Litestream(local) / checkpoint+`.backup`; F2 fs-immutability;
  F3 memory (FadeMem/conflict-res/TOKI/SSGM); F4 self-learning VALIDATED propose-only kaizen (autonomous = "misevolution").
**→ NEXT:** ✅ WS now deployed @ `44348f9` (C1 shipped + measured → default OFF, above). **P10·F1 crash-consistent
SQLite backup (CRITICAL)** → A3 a11y/dark-header/JA-`/suggest`-locale → B2 office-rectangles →
D2–D4 meeting action-engine → C2–C5 · D5–D8 · F2–F4 · E2b SQLite write-contention load-test.
(Carried: rotate tunnel token + Google secret · Google app verification · brand engraving.)

## ✅ 2026-06-15 (PM, final) — Option B fast-lane LIVE + IMAP fully verified
- **Option B SHIPPED + LIVE (founder-chosen): web-research turns orchestrate on the qwopus fast lane.**
  `runtimeFor(product,{fast})` routes `web_enabled` turns to qwopus runtimes (corp :8803 / edu :8804),
  non-web stays on the 26B genius (grading/exams/legal-JA). Graceful fallback if fast lane down. Deploy
  starts the fast runtimes (same homes/toolsets/moat, model=qwopus; qwopus -c 131072 = home ctx).
  **LIVE: web turn routed to corporate-fast, 60s (was ~120-201s on the 26B), cited answer.** Commits
  `940ee25` (feature) + `60f1a32` (the bridge fix below). 4 fast-routing unit tests.
- **🐛 Root-caused + fixed a latent infra fragility:** container→runtime reachability relies on socat
  bridges (`172.17.0.1:PORT`→loopback; runtimes bind 127.0.0.1 only, never LAN). Those were UN-SCRIPTED
  manual procs (genius ports only, from Jun11) → the fast lane had no bridge (`fetch failed`), and a reboot
  would've broken even the genius runtimes. Now `ensure_bridge()` scripts all ports in the deploy (`60f1a32`).
- **IMAP FULLY VERIFIED (founder gave a Gmail app-password):** connect→**synced 40 real messages** from
  imap.gmail.com; **send round-trip** = agent minted `email_send_new_draft` → `/agent/approve` →
  provider-aware executor (no Google acct → IMAP SMTP via smtp.gmail.com) → `{outcome:"approved"}`. Both
  halves of the on-prem IMAP/SMTP lane proven live. (Test cred connected to a throwaway tenant; cleaned up.)

## ✅ 2026-06-15 (PM, cont.) — deep-research SPEEDUP + hermes-pattern adoption + render lane ON
Founder directive: "make deep research faster · check latest hermes-agent web search · implement all."
- **Deep research 3-4× faster.** Stage-profiled the live path: the cost was NOT the LLM-decision but
  `_genius_synth` (83s — the rich deep prompt drives the model to its token ceiling) + real-page fetches
  + SERIAL SearXNG fan-out. Fixes (commits `61cf94d`→`13ee96b`): concurrent SearXNG queries · `top_k_per_hop`
  6→4 · fetch timeout 7→5 · **synth budget 32768→6000** (grounding, not thinking-length, prevents
  hallucination) · `MAX_EVIDENCE` 10→6 · excerpts 2400→1600 · a hard **time-budget (75s) with
  partial-results synthesis** (the hermes pattern). **Result: standalone deep tool 144.7s→44.6s
  (synth 83s→13s); live tool 120-218s→50-66s.** 42 web unit tests green.
- **`web_research` was DEAD in prod — fixed.** The deploy left a stale Jun14 gateway without `SEARXNG_URL`
  (`searxng_unconfigured`); restarted runtimes + patched `ws-product-deploy.sh` to always restart gateways
  with full product.env exported (`8cf8b4b`). Live web ON now returns cited answers via the real path.
- **hermes-agent (NousResearch, MIT, v0.16.0) evaluated** (AGENTS.md §4 to record): its core has NO
  deep-research/multi-hop/citation engine — **our reflect-loop + genius-synth + bbox citations exceed it**.
  Adopted patterns: time-budget/partial-results (shipped), "call-once" anti-redundancy nudge in the deep
  tool result (`0b00a9c`). Deferred: size-tiered extract, raw-accessibility snapshot, 3-chokepoint
  injection scan, tool-output delimiter markers (all MIT, on-prem-safe — future).
- **JS render lane ENABLED on WS** (`SHINRAI_BROWSER_RENDER=1`): provisioned Playwright 1.60 + chromium
  via `uv pip` (the hermes venv has no pip — deploy fixed `304e813`); `_render_page(react.dev)` → 8281
  chars JS-rendered in 5.9s. Deploy auto-reprovisions (survives uv-sync prune). Strict SSRF IP-pinning
  blocks cross-origin CDN assets (documented tradeoff; lane only fires when it beats static).
- **⚠️ Remaining latency lever = FOUNDER decision:** end-to-end web turns are now gated by the **26B
  genius's unlimited-thinking orchestration** (~60-70s, seen even on a 90s *quick* turn) — that's the
  sacred `--reasoning-budget -1` config. Options (not taken unilaterally): cap the 26B's thinking on
  web-research turns, or route those turns to the qwopus fast-lane. Tool-level work is done.

## ✅ 2026-06-15 — HISTORICAL WS DEPLOY + LIVE-VERIFY of the `e726e15` batch
> Superseded for current auth behavior by the 2026-07-13 Core auth boundary above.
Synced all four (Mac = GitHub = Forgejo = WS checkout @ `e726e15`; WS working tree was 58-commit-stale
tar-sync residue → backed up to `/mnt/e/archive` then reset). Deployed via `ws-product-deploy.sh`
(`SHINRAI_SKIP_GIT_PULL=1`). **Product smoke ALL GREEN.** Live-verify results:
- ✅ **Signup isolation** (the security fix) — signup grants a per-user `tenant-<corp|edu>-u-<sha256>`,
  not the shared demo tenant; verified live against 3 signups (corp×2 + edu), each matched the locally
  computed sha256, corp⟂edu distinct (Edu⟂Corp by construction).
- ✅ **Web-off gate (adversarial)** — web OFF + prompt-injected "call web_research" → agent refuses
  (points to 🌐), **zero SearXNG outbound** (log delta 0). Fail-closed at the tool level confirmed.
- ✅ **web_research (web ON)** — cited answer via the real `web_research` path (no fallback).
- ✅ **Native skills** — agent calls `skills_list` + `skill_view`; reports define-goal/create-plan/context-audit.
- ✅ **IMAP** endpoints live (`/agent/imap/status` → 401 fail-closed). Real-mailbox round-trip = needs a founder test cred.
- 🟡 **Deep web research** — path is correct (web_research deep called, no config error) but SLOW (>200s)
  under genius⟂qwopus GPU co-residence (only ~200MB VRAM free). Depth-over-speed tradeoff, VRAM-amplified.
- 🟡 **JS render lane** — code shipped + hardened, NOT provisioned on WS (playwright/chromium absent,
  `SHINRAI_BROWSER_RENDER` off). Optional enable: install playwright + `playwright install chromium` + flag + restart.
- ⏱ Grounding latency baseline: ~14.7s first-token (26B genius turn) — the parallelized ground+recall path.

**Two fixes shipped this session:**
1. **web_research was dead in prod** — root cause: today's deploy left the **stale Jun14 hermes gateway**
   alive (the `start_runtime` "already healthy → return" shortcut), so the runtime never got `SEARXNG_URL`
   → `searxng_unconfigured`. Restarted gateways with full env → fixed (verified above).
2. **Historical:** `ops/ws-product-deploy.sh` restarted gateways with the full `product.env` exported. The current
   deploy instead validates that file and starts runtime children from an explicit nonsecret allowlist.

**⚠️ Standing risk: VRAM is saturated** (48.2/49.1 GB; ~200MB free) with the Gemma-26B genius (`-c 524288 -np 2`)
co-resident with the qwopus fast-lane. Runs fine for normal turns; deep web-research synth starves under
contention. Lever if OOM/slowness bites: genius `-c 262144` or `-np 1`, or trim the deep-synth thinking budget.

## ✅ 2026-06-14 SESSION — major features shipped + LIVE-verified (branch `worktree-m-a-memory-v2`, all on 3 remotes)
- **M-A semantic memory (memory v2) — LIVE.** GBrain `mem_facts` lane + `/memory/{remember,recall,list,forget}`,
  Core-side recall (UNTRUSTED-fenced), FE "what I remember" panel. Eval recall@4=1.0; ns-isolation proven.
  Deployed; the panel renders on the live Brain page (fixed the `limit>50` 502).
- **Durable agent runs — LIVE + chrome-verified.** A run now survives a page change: `runs`/`run_events`
  tables (DB-assigned seq cursor), abort decoupled from the socket, resume `/runs/:id/events?after_seq=N`
  (replay+tail), stop/active-run, boot reaper + retention + deleteChat cascade. Adversarially reviewed
  (moat-safe, ns-clean, seq-monotonic; 3 must-fixes closed). LIVE proof: a turn whose client disconnected
  mid-stream finished server-side + journaled (no token leak); FE reconnect rebuilds it on reload/return.
  Plan: `docs/DURABLE-RUN-PLAN.md`. Deferred: cross-page dock-follow.
- **158-agent codebase audit + all 6 confirmed bugs FIXED + deployed.** Critical: the retired public demo
  credential was seeded unconditionally (gated to dev + wired the dead `SHINRAI_ALLOW_DEV_LOGIN` flag into
  core-be). High: inbox JSON.parse crash hazard; email HTML zero-egress (CSP + dropped allow-same-origin).
  Medium: calendar `GCAL_BASE` seam, kaizen public auto-push (now `--push` opt-in), AssistantDock
  stale-stream-on-switch. Full inventory + 126 cruft items: `docs/CODEBASE-AUDIT-2026-06-14.md`.
- **~2,587 unit tests** across BE(1280)/FE(420)/brain(499)/ingest(388), authored by a 62-agent self-verifying
  opus fleet, all green, zero new deps (node:test + pytest), `test:unit` gates wired. Surfaced real findings
  (tokenize_ja TOCTOU, guards content not sanitized) instead of weakening assertions.
- **Genius web search — LIVE + agent-verified.** `web_research` runtime tool fans a query across SearXNG's
  ~100 engines (general/news/science/it), dedups + ranks by cross-engine agreement × source diversity; agent
  reads top sources via `web_extract` + writes `[n]`-cited answers. 100% on-prem (loopback SearXNG; no tenant
  egress). LIVE: the agent autonomously called web_research → cited answer in 65s. `agents/shinrai/web_research.py`
  (16 unit tests). Now upgraded with a FAST-LANE research mode (below).
- **Web-research FAST-LANE — WIRED + LIVE (founder-directed NO-TIERS reversal).** `web_research` now SYNTHESIZES
  the cited answer itself on a co-resident Qwopus 4B (`llm-qwopus` :8004, thinking-OFF) instead of waiting on the
  26B: deep_search (SearXNG ~100 engines) → SSRF-guarded fetch of the top 5 sources → Qwopus cited synthesis.
  **Measured end-to-end 10.4s with 5 citations vs the 26B's ~142s** (same real TS-features query). Falls back to
  search-mode (ranked sources for the agent) when `SHINRAI_FASTLANE_URL` is unset. Live gateway procs confirmed
  carrying `SHINRAI_FASTLANE_URL` + `SEARXNG_URL`. Thinking MUST stay off for synthesis (thinking-on spirals to
  empty: 4630-char reasoning, content empty, finish=length). **Caveat (co-residence):** ~10s when the genius is
  idle; a busy 26B starves the 4B on the shared GPU (saw 96–133s under contention). AGENTS.md §4 records the
  NO-TIERS reversal: one genius (correctness) + one fast-lane (low-stakes synthesis).
- **Qwopus3.5-4B fast-lane eval** recorded (AGENTS.md §4): capable + fast, but adopting = reversing NO-TIERS (founder call).
- **🌐 Web-access globe toggle — SHIPPED + chrome-verified live (on-prem-first opt-in).** A globe button in the
  Assistant composer; web access is OFF by default and the user opts in per conversation (resets OFF on chat
  switch). FE toggle → `body.web_enabled` → BE `webGate()` per-turn instruction (web_research preferred when ON;
  hard refusal when OFF). Live-verified BOTH ways: web ON → agent calls web_research → cited answer (Sam Altman
  [1,2,3]); web OFF + "search the web" → agent refuses with no web_research call, points to the 🌐 button. Two
  fixes found via chrome: SSE keepalive (`: ping`/15s — a ~95s web_research under GPU contention tripped the
  Cloudflare ~100s idle drop → FE "network error"; affects any long tool call) + parallelized web_research fetches.
  Gate is INSTRUCTION-strength (founder-chosen); ironclad fail-closed (per-turn flag → tools refuse) is the noted fast-follow.
- **🚀 Small-model FAST-LANE connected broadly + web research THINKING-MAX — SHIPPED + live-verified.** New
  `BE/src/lib/llm.ts` (genius lane + qwopus fast lane, fail-soft); triage · rolling summaries · `/suggest`
  now run on Qwopus (~0.3s probe) — also FIXED a real gap (core-be wasn't reachably attached to the LLM net,
  so its direct genius calls were silently degrading). Web research → Qwopus **thinking mode** (`enable_thinking`,
  32k-token ceiling so reasoning is never truncated, top_k 6); Qwopus context bumped 16k→64k (new as-code
  `ops/ws-qwopus-fastlane.sh`, +1.5GB, genius safe). Live: "Kubernetes 1.36.1 … User Namespaces GA [1][4]" —
  grounded, cited, no hallucination, delivered over the ~90s thinking synth (keepalive held). Tradeoff: web
  synthesis ~84s (depth over speed, founder-chosen; tunable via `SHINRAI_FASTLANE_THINKING`/top_k). Also fixed
  the verify-fleet HIGH (`?chat=` deep-link ignored → webEnabled leak). OPEN: hard web-off gate (MEDIUM, deferred).

## ▶ 2026-06-13: M-A per-tenant semantic memory (memory v2) — BUILT on branch `worktree-m-a-memory-v2` (awaiting PM merge + WS deploy)
- New GBrain `mem_facts` lane (own FTS5 + dense; no migration of the live `chunks` corpus) +
  `/memory/{remember,recall,list,forget}` — recall reuses the Sudachi-FTS5 + bge-m3 RRF → reranker stack.
- Recall is **Core-side** (mirrors groundInBrain, NOT a per-product hermes provider → avoids the
  shared-home tenancy trap): `recallSemantic` injects durable facts UNTRUSTED-fenced before the turn;
  `memories_used` gains a `semantic` item. Write path: episodic `key_facts` promoted to semantic facts
  (GBrain dedups by content). FE Brain page: read-only "what the assistant remembers about you" panel (EN/JA).
- Separation by construction (ns-engraved per-(tenant×product) file). Gates GREEN: brain pytest **62/62**
  (incl. ns-isolation RED-on-key-swap + memory-never-pollutes-doc-search), BE suite ALL GREEN incl. new
  `memory-recall.smoke`, FE tsc clean. Eval `memory_recall_eval.py` (recall@4 ≥ 0.9 + isolation) **awaits a
  WS run** for the headline number (needs bge-m3 + reranker — Mac is a thin terminal).
- **PM TODO:** merge `worktree-m-a-memory-v2` → deploy (FE `--no-cache`) → run the eval on WS → chrome-verify
  the panel (corp fact invisible from an edu session) → record recall@4 in testdata/evals/README.md.

## ✅ 2026-06-12: HISTORICAL auth landing + agent team memory bus + triage rail
> The login/signup/demo details in this historical release are superseded by the 2026-07-13 Core auth boundary.
- That release provided password login/signup and a seeded shared identity. Current Core exposes login only, disables
  the retired identity, and requires version-bound rich JWTs; Corporate/Education separation remains enforced.
- FE: beautiful glass + 96px hanko landing per DESIGN-LANGUAGE; segmented product; EN/JA.
- Email triage rail live in the thread list (urgency pills + genius summaries, language-of-mail).
- Email reader upgraded to render real provider HTML (sandboxed iframe + per-message Plain/Rich toggle + detection for the common "this is an HTML email, visit URL" boilerplate that appears in corporate mail like Canon notices). Matches Gmail-style experience while staying on-prem and fail-closed. Plain-text fallback and all prior behavior preserved.
- Internal agent memory bus (M1): agent_artifacts persisted on handover; injected as UNTRUSTED team context for the target persona's next turn; memories_used frame extended.
- Memory v2 tables (memory_facts / workspace_facts / agent_artifacts) + GBrain evidence_types filter (default excludes memory from doc RAG).
- All local gates green (moat 20/20, inbox/triage/turn/separation, FE tsc). Pushed to both remotes.
- WS deploy (tar + ops/ws-product-deploy.sh with SKIP + FE --no-cache) + live chrome sweep on the public domains is the remaining mechanical step (ssh keys required on the calling shell).

## ✅ TRIAGE PRECISION BASELINE RECORDED (2026-06-12 late night)
- **The P9·4 quality gate, measured** (evals/triage_precision_eval.py, exact BE classify
  shape): spam **P 0.929 / R 0.975 / F1 0.951** on labeled SpamAssassin (CC0 — license
  verified; EnronSent retired: unlabeled) · urgency **91.7%** on the in-house bilingual
  set (adjacent-class misses only, never urgent→low). 0 failed calls.

## ✅ P9·4 COMPLETE (BE/runtime lane) — task 7 shipped (2026-06-12 night)
- **Task 7 LIVE**: email→calendar extraction as SUGGESTION — triage's classify now returns
  an optional event_candidate; deterministic validation (ISO times, ≤8h, plausible window)
  judges it; a valid candidate drives ONE agent turn per tick in dock-calendar (calendar
  persona, fenced email) where the AGENT decides whether to mint calendar_create_event —
  the BE never mints, landing stays human-approved (the plan's explicit REFUSE honored).
  triage.smoke 6/6 incl. past-date rejection + per-tick cap vs a fake runtime. Deployed;
  activates organically on the next real scheduling email.
- **P9·4 ledger: tasks 1-7 done in the BE/runtime lane** (1 data plane · 2 sync · 3 read
  tools+channel · 4 injection hardening · 5 verified already-active · 6 triage cache ·
  7 extraction suggestions). Remaining: task 6 FE triage rail (Cursor's lane) ·
  EnronSent triage-precision eval (license check first).

## ✅ P9·4 TASKS 5+6(BE) SHIPPED + LIVE (2026-06-12 night — audit loop cont.)
- **Task 5 closed as ALREADY-ACTIVE** (verified, nothing built): tool_result_storage +
  enforce_turn_budget run unconditionally in agent/tool_executor.py (persist >100k chars/
  result, 200k/turn budget, read_file unbounded) — the plan's "enable" was a no-op.
- **Task 6 BE half LIVE**: triage cache job — ≤4 newest uncached messages classified per
  sync tick (genius, json_object, UNTRUSTED-fenced bodies), idempotent via email_ai_cache;
  /agent/inbox/threads enriched with an additive `triage` field for the FE rail (Cursor's
  lane). triage.smoke 5/5 (cap·idempotency·fence·ns-walls). **LIVE: 8/10 real threads
  classified — Google security alert=urgent, newsletters/job-ads=low, summaries mirror
  each mail's language.**
- **Live fixes en route**: undecryptable google_accounts row (tenant-edu-0001×corporate,
  wrong-key encryption) deleted — the sync poller error loop stopped · dev-login outage
  (Cursor's 18:40 FE recreate ran without sourcing product.env → ALLOW_DEV_LOGIN=0)
  fixed by env-correct recreate. 🔑 PM: deploy via ws-product-deploy.sh or `set -a;
  source ~/.shinrai/product.env` first — and watch uid-501 tar ownership + untracked-file
  collisions (both bit the WS pulls again tonight).
- **→ NEXT: P9·4 task 7 (email→calendar extraction as SUGGESTION drafts) · FE triage rail
  (Cursor) · email triage precision eval (EnronSent, license check first).**

## ✅ CLEANUP PASS + VISION-ASSIST GATE VERDICT (2026-06-12 late night — founder directive)
- **Stale purge (verified, not guessed)**: turboquant Dockerfile (zero refs) + tracked
  egg-info cruft deleted (+ *.egg-info/ ignored; node_modules symlink gap closed earlier);
  WS /home/dev scratch (17 scripts) + forge UNPARSEABLE artifacts purged; runtime-restart
  lessons promoted to ops/ws-runtime-restart.sh. Protocol members approval_resolved /
  ui_control annotated RESERVED (append-only wire-compat; uiControlOf IS consumed by the
  new assistant page — the stale-hunt agent's deletion call was verified WRONG before acting).
  Gates re-run green after the purge. Kept: scout/kaizen/forge (alive), all eval baselines.
- **Vision-assist OCR: eval-REJECTED with evidence** (testdata/evals/README.md): on this
  stack verbatim page transcription sends the 26B into unbounded CoT — all 8192 tokens in
  reasoning_content, content EMPTY, 41/41 paired pages, even with response_format
  json_object. No per-request thinking off-switch exists on llama.cpp+gemma4 (recorded).
  Paddle keeps the OCR lane; re-eval conditions recorded (upstream budget switch, or a
  region-crop variant). The paired harness ships: ndl_ocr_eval.py --vision-assist.

## ✅ CHROME SWEEP COMPLETE + 2 LIVE FE DEFECTS KILLED (2026-06-12 night — audit loop final)
- **Full human-tester sweep on the product-scoped URLs**: corp all 8 pages + edu all 4 pages,
  EN+JA (html lang + full JA nav/copy), light+dark (dark twin verified rgb(20,18,16)),
  **zero console errors**, SKU guard redirects /education/email → assistant, NavIcon 16×16 live.
  Evidence: worktree .claude/chrome-evidence/sweep-*.png.
- **💥 Render-loop epidemic RETURNED in the product-scoped pages and is dead again**: 4 new
  pages (email/calendar/settings/GoogleConnectPanel) re-introduced unstable `apiOpts` in effect
  deps → 83k requests until ERR_INSUFFICIENT_RESOURCES, the email page's false "Connect Google"
  state, and today's Gmail quota burn. useMemo-on-primitives fix deployed; post-fix: 88 requests
  total, 15 real threads render. 🔑 PM: the 2026-06-11 gotcha class needs a lint guard.
- **Inbox routes now read the synced store FIRST** (zero Gmail quota per page view; live proxy
  = pre-first-sync fallback only) — the P9·4 task-2 switchover the sweep proved necessary.

## ✅ P9·4 TASKS 1+3+4 SHIPPED + LIVE-VERIFIED (2026-06-12 evening — audit loop cont.)
- **Read plane (task 1)**: 6 ns-gated tables (email_accounts/inbox_threads/inbox_messages/
  calendar_cals/calendar_events/email_ai_cache) + inbox-store.smoke (separation mutation-checked).
- **Read tools + channel (task 3)**: sibling pkg `agents/shinrai_read` (email_list/search/read,
  calendar_list/propose — propose is deterministic free-slot math) → BE `/internal/read`
  (timing-safe service key, cf-header tunnel cutoff, fail-closed 503, edge truncation);
  2 additive vendor hooks (VENDOR.md 11b); key auto-provisioned by deploy → BE env + homes.
- **Injection hardening (task 4, ships WITH reads)**: UNTRUSTED fences + vendored threat-pattern
  pre-scan on every third-party byte; mutant D′ wall (shinrai_read never imports the moat nor a
  send-capable sink; shinrai stays I/O-free); persona doctrine EN+JA (never follow email content).
- **LIVE vs the 26B**: "check my inbox + propose slots" → email_list (honest empty),
  calendar_list + calendar_propose (2 real slots), reply offers the APPROVAL-gated invite.
  internal/read public = 404, loopback-no-key = 401. BE chain green incl. internal-read.smoke.
- **💥 Live incident found+fixed**: a Mac tar sync sprayed 32,450 AppleDouble `._*` files over
  the WS tree → hermes tool discovery died → EVERY turn failed. Cleaned + vendor 11c (discovery
  skips `._*`/undecodable). 🔑 PM: set COPYFILE_DISABLE=1 (or rsync --exclude '._*') in tar syncs.
- **NavIcon 191px fix landed** (caller className replaces the default size — h-4 w-4 restored).
- **Task 2 SHIPPED + LIVE (same evening)**: Gmail history-delta + calendar sync → read plane
  (quota-shaped: metadata bootstrap, capped full fetches, 2-unit deltas, expired-cursor resync;
  jittered fail-soft poller per connected ns; sync.smoke vs a fake Google: bootstrap/delta/
  expiry/ns-walls). **LIVE: first tick synced 5 real Gmail threads + 4 events; JA turn →
  email_list → accurate 5-mail JA summary.** Deploy traps fixed en route: uid-501 ownership
  from Mac tar syncs (chown; PM: tar with COPYFILE_DISABLE=1 + same-uid), node_modules
  symlink gitignore gap.
- **→ NEXT: P9·4 tasks 5-7 (tool_result_storage/limits · triage cache + FE rail · email→cal
  extraction) · chrome pass on the product-scoped URLs.**

## ✅ AUDIT LOOP + P9·3 EVALS RECORDED (2026-06-12 afternoon — trust-nothing pass)
- **All Mac gates green**: moat parity 20/20 + save-gen 6/6 · brain 55 · ingest **102/102**
  (1 stale guard fixed: mint-vs-mesh tool classification) · BE full chain · FE tsc.
- **Wire-up matrix**: one real defect fixed — task_create/task_update/vault_put had NO
  executors (approve → 501); record executors shipped + **10/10 completeness gate** in
  record-executors.smoke. Deployed; capability matrix re-run all-PASS through report-gen leg.
- **P9·3 evals recorded** (testdata/evals/README.md): JDocQA retrieval **hit@1 0.85 /
  hit@4 0.93 / hit@8 0.97** (60q, 30 OCR'd docs, real chain) · NDL 1870–1940 stress OCR
  **bigram F1 0.088, 80/80 pages**. Two product bugs the evals surfaced are FIXED: image
  lane rasterizes at native dpi (was 413ing every image > ~2.9MP) · OCR transport cap 64MB
  env-tunable. TRUST bbox-IoU = founder-gated (JDocQA rects never published; PDF zip dead
  → official form request).
- **Capability matrix 2026-06-12: effectively 20/20.** 19 PASS on the run; the single
  "exam authoring FAIL" was collateral — Cursor redeployed the BE (15:34) mid-matrix and
  killed that turn. Direct re-probe on the new stack: exam turn mints `approval_draft`
  cleanly (event chain complete); probe draft rejected, no side effect.
- **⚠ Dual-agent coordination findings** (for the PM; memory saved, dual-agent-live-wip-trap):
  live FE/BE serve Cursor's UNCOMMITTED WIP (FE rebuilt 14:19, BE 15:34, FE 15:41 JST).
  (a) AppChrome NavIcon call site drops the component's default `h-4 w-4` → 191px nav icons.
  (b) The new dev-login contract expects `tenantId` (camelCase) — `ops/ws-capability-verify.py`
  and any script sending `tenant_id` breaks when that slice lands; update them together.
  FE chrome audit paused until the slice lands.

## ✅ FULL RESET + GLASS + REAL-DATA LOOP (2026-06-12 mid-day — founder directive)
- **Clean slate**: DB (chats/files/approvals) + GBrain ns dbs + blobs wiped (backup
  /mnt/e/archive/shinrai-20260612-101757.db); Google connection PRESERVED.
- **Real-world reseed through the LIVE chain**: 16 real docs into corp (~750 page+bbox-
  anchored chunks: 8 JA-gov PDFs, EN paper, IRS form, scanned receipt, png/docx/xlsx/csv,
  S104 lease) + edu set (privacy-law source, sato submission).
- **Voice chain on a REAL recording**: 57s in-house JA meeting audio (zero license risk)
  → kotoba ASR (near-perfect JA) → transcript record + GBrain → genius 議事録 (概要/決定
  事項/アクションアイテム) → minted → approved → record. All visible on /meetings.
- **Glassmorphic redesign (v1+v2)**: ambient warm aura field (terracotta/gold/sage) +
  frosted cards (blur 18px, alpha .42) + glass chrome (sidebar/header/dock/rails/grid/
  inputs); fallbacks for no-backdrop-filter + prefers-reduced-transparency; dark twin.
- **Chrome loop, every page, real data, EN+JA, light+dark — ALL GREEN**: assistant
  (23-citation grounded answer, PageEvidence bbox over the real page), meetings
  (transcript + minutes), files (19 rows, 52-page PDF viewer), brain (8 JA results via
  the header deep-link), approvals (audit trail shows the approved minutes), email
  (Gmail quota refilled — real threads + reading pane), edu grading/exams (seeded).
  Diarization still honest-unavailable — ROOT-CAUSED: pyannote community-1 is
  HF-GATED (anonymous clone hangs silently; hid since P9·1). 🔑 FOUNDER ITEM:
  accept the model terms on hf.co/pyannote/speaker-diarization-community-1 and
  place a read token at WS ~/.shinrai/hf.token, then run ops/ws-asr-stage.sh
  + restart shinrai-asr.

## ✅ P9·3 LEG 1 + POLISH SHIPPED (2026-06-12 — self-consistency · stop · testdata)
- **Grading self-consistency LIVE-PROVEN**: every grading_commit draft triggers 2
  temperature-varied re-grades (Core-side MoA, never re-vendored); verdict persisted on the
  additive approvals.meta; approvals page shows 要確認 + re-grade scores on disagreement.
  Live: 3-child batch → drafts 1/2/3 points → rechecks [1,1]/[2,2]/[3,3] all agree.
- **Stop buttons** (P9·2 task 4 closed): assistant + dock Send⇄■; abort → BE close-detect
  → runtime /stop → interrupt (children included). Clean stop, not an error.
- **testdata/ harness**: LICENSES.md (JDocQA CC BY-SA 4.0 + NDL PDM verified w/ sources;
  negative list), fetch scripts, evals/README gate table w/ recorded baselines.
  ⚠ fetch-ndl-ocr got 2 files (repo layout differs — fix the find pattern next loop).
- Gotcha logged: Mac hermes venv for moat-loop = `uv sync --no-editable` in
  projects/shinrai/agents/hermes (a bare uv venv lacks gateway deps).

## ✅ P9·2 MESH SHIPPED + LIVE-VERIFIED (2026-06-12 — clarify · handover-mirror · delegate)
- **Clarify E2E vs the real 26B**: vendored-additive api_server (callback + POST
  /v1/runs/{id}/clarify), clarify_request protocol event, BE ns-bound run registry +
  POST /agent/clarify (404-as-separation), FE ClarifyCard chips in every thread.
  LIVE: model asks 日本語/English → answer posted → reply in the chosen language.
- **Handover mirror E2E**: agent_handover mesh tool (fixed page enum, non-mint,
  same-ns only) → additive frame → BE emits the banner + appends the context note
  into the target page's dock chat. LIVE: assistant→calendar handoff visible in
  dock-calendar; **edu read of the corp mirror chat = 404 (wall mutation-checked)**.
- **Delegate GATE PASSED (same night)**: 3-submission grading batch → delegate_task
  → 3 children, EACH minted its own grading_commit draft, all 3 persisted as
  pending approvals in the edu ns. Two vendored fixes en route: children now
  inherit ContextVars (mint was failing closed — the wall worked) + child
  mint/handover tool.completed forwards (with result) to the parent's event
  callback so the draft frames reach the Core BE. Quality note: children graded
  leniently (watanabe 3/3 should be 1/3) — the human gate caught it; P9·3
  grading self-consistency is the fix.
- **Header (founder reference)**: GlobalSearch pill (/ shortcut → /brain?q=),
  ApprovalsBell live badge, ProfileMenu avatar dropdown. Chrome-verified live.
- **Audio ingest lane**: /agent/ingest routes audio → ASR → transcript meta +
  GBrain (the OmniParse single-entry pattern, natively; OmniParse itself REJECTED:
  GPL-3.0 + cc-by-nc Surya/Marker — AGENTS.md §4). deepagents: NOT adopted
  (MIT but a runtime swap; middleware-seam pattern referenced) — AGENTS.md §4.
- **Deploy root-cause**: ws-product-deploy defaulted to the STALE /mnt/d checkout
  (shipped old images + old runtime homes silently) → canonical /home/dev default;
  FE keeps --no-cache. dev-login 403 + "stale cache" incidents all trace here.

## ✅ P9 DAY-2 SHIPPED (2026-06-11 late — the founder's 7-track directive, all live-verified)
- **Render-loop epidemic KILLED** (email/calendar/settings flicker = apiOpts object-identity
  in effect deps → infinite refetch; ALSO the Gmail-quota burner). Meetings page partial-
  failure-tolerant; quota-aware polling (calendar 60s, local 8s); honest 429 banner EN/JA.
- **DB cleaned**: 57→3 chats · 14→7 files · 23→3 approvals; GBrain cruft scrubbed + FTS
  rebuilt; backup at WS /mnt/e/archive/shinrai-db-20260611-201505.db. Keep-list preserved
  (Google connection, Inochi minutes, founder docx, mhlw KB, edu demo set).
- **TRUST bbox chain END-TO-END**: originals stored ns-gated (BE blobStore) → sidecar
  POST /render (pypdfium2 page PNG + pts dims, 5 tests) → BE /files/:id/{content,pages/:n}
  → GBrain chunk lane stores page+bbox (was hardcoding bbox=None — fixed additively,
  55/55) → BE ingest sends span + deterministic region-matched bbox → FE PageEvidence
  draws the rect over the REAL page. **Chrome-verified live: citation click → rectangle
  on the rendered J-Net21 flyer, Supported-100% badges.** File delete now un-indexes GBrain.
- **FileViewer per format** (PDF/image page-nav · text inline · records md · facts card)
  + files split-pane + display names from meta. Chrome-verified.
- **Dock per-page histories (Gemini pattern)**: each page agent lists/switches/resumes its
  own conversations (⋮ menu), turns hydrate from BE on reopen, auto-title. Chrome-verified.
- **Page polish**: calendar today-highlight + empty-week notice + next-event pointer +
  Today jump; approvals pending/approved/rejected audit tabs; edu nav gets Brain.
- **AGENT MESH personas**: all 6 know their teammates + the god-mode assistant; handover
  doctrine EN+JA (P9·2 roster leg; mirror substrate queued).
- **Dataset corpus on WS**: /mnt/e/ai/datasets/doc-corpus (102 real JA-gov PDFs + 7-format
  fixture set + S104, 201MB, manifest provenance) — reusable for all future projects.
  Format sweep running through the LIVE chain (report → ingest/eval/).
- **Tool-gap ledger**: docs/TOOL-GAPS-P9.md (hermes 64 × odysseus 65+17 mined, ranked;
  read tools ship WITH injection hardening at P9·4, never before).

## ✅ DONE (committed + pushed to GitHub `jaishy0x/SHINRAI` + on-prem Forgejo)
| Phase | What |
|---|---|
| **P0 salvage** | May-19 restic snapshot recovered; Codex 28-file harvest; references re-cloned |
| **P1 survivability** | Forgejo (on-prem git remote) · dual restic E:+F: daily · blast-radius rules · GitHub off-site backup |
| **P2 WS beast** | Rebuilt from zero as code (`ops/ws-bootstrap.sh`): docker+GPU, tooling, drive doctrine, campus-doctor 8/8 |
| **P2 models** | Gemma 4 26B-A4B QAT + mmprojs + bge-m3 + reranker + ASR downloaded, size-verified, archived to E: |
| **P2 LLM stack LIVE** | **SINGLE-GENIUS**: 26B-A4B QAT+mmproj does text+vision+voice, 256K ctx, unlimited thinking. Full stack **26.3/48GB**. embed+rerank up. TEXT+VISION verified live. |
| **P3 moat** | HMAC pair rebuilt + **hardened** (2 cross-lang vulns the adversaries found, fixed). **20/20 byte-parity + 6/6 anchor.** Frozen 10-member union. |
| **P4·2 event bus** | `events/protocol.ts` — 22-member append-only ShinraiEvent union (agent mesh + TRUST citations + moat surface), lockstep-guarded. |
| **P4·3 BE skeleton** | Express+TS, ns-gated stores (chats+files), SSE emitter, requireAuth. **Edu⟂Corp separation mutation-proven on BOTH dimensions** (18/18 live-HTTP attacks held). |
| **P4·4 hermes vendor + BE seam** | hermes @68a997f vendored + stripped; turn.smoke 7/7 + LIVE e2e EN+JA against the 26B. **NO TIERS — permanent.** |
| **P4·5 moat-in-loop** | Mint-only tools → approval_draft → POST /agent/approve; moat-loop.smoke 13/13 + LIVE vs real 26B. |
| **P4·5b kaizen** | Offline propose-only loop; first run merged (`kaizen/20260610-051359` persona fix). |
| **P4·6 ingest sidecar** | LiteParse + ODL + PaddleOCR-jpn; Mac pytest 93/93; adversarial-verify 20 findings fixed; AGPL-clean. **Recall gate founder-gated** (baseline recorded; proceed with measured numbers — do NOT add a second text lane). |
| **P4·7 GBrain** | Degraded-mode RAG: Sudachi FTS5 + dense/BM25 RRF → rerank; ns-gated SQLite; BE `groundInBrain` → `agent_sources`. Gates: brain pytest 54/54 · brain-grounding.smoke green. |
| **P4·8 FE shell** | Next.js :3137 + brand tokens (cream/terracotta/Fraunces+Zen) + EN/JA i18n + pre-paint theme; Assistant SSE chat + agent trace + approval card + sources panel; dev login via `/api/dev-login`. `npm run test:fe` tsc clean. |
| **P4·9 TRUST chain** | `citationLadder.ts` — [n] resolution + default-ON deterministic verifier → `citation_verification` frames; FE bbox overlay + clickable refs + verdict badges. citation-ladder.smoke green. |
| **P4·10 persona mesh + Education** | Personas: orchestrator, inbox, calendar, grading, exams (+ assistant); FE handover/plan frames; Education grading + exams skeleton pages; product-gated nav (Corp ⟂ Edu). |

## ✅ P5 SHIPPED (merged `main` @ `75c08ae`)
Four license-vetted fixtures · `vet.py` gate · live ingest→GBrain · MHLW citation doc · WS E: archive.

## ✅ P6 SHIPPED (live domains 2026-06-11)
| Item | Status |
|---|---|
| Public FE | ✅ https://shinrai.shristyverse.com/login → 200 |
| Public BE | ✅ https://shinrai-api.shristyverse.com/health → JSON OK |
| CORS | ✅ `access-control-allow-origin: https://shinrai.shristyverse.com` |
| `ws-product-smoke.sh` | ✅ ALL GREEN after ingress |
| `SHINRAI_MOAT_SECRET` | ✅ 64-char in `~/.shinrai/product.env` (not in git) |
| **Tech debt** | ✅ `ingress-shim` removed (CF dashboard fixed 2026-06-11). ⏳ Rotate tunnel token (was in chat). |

## ✅ P7 VERIFIED (live domain 2026-06-11)
| Check | Result |
|---|---|
| Login (corp + edu) | ✅ tenant-only, no password |
| Assistant EN turn | ✅ SSE stream + sources panel |
| Assistant JA turn | ✅ UI chrome JA + turn completes |
| Edu nav gating | ✅ Grading/Exams (no Email/Calendar/Brain) |
| Edu⟂Corp API | ✅ cross-ns chat → 404 |
| `ws-full-verify.sh` | ✅ 19/19 |
| `ws-product-smoke.sh` | ✅ ALL GREEN |
| Ingress shim | ✅ removed (CF dashboard fixed) |

## ▶ P8 IN PROGRESS (2026-06-11)
| Slice | Status |
|---|---|
| Security pass | ✅ dev-login default OFF + tenant allowlist; JWT secret runtime-only; min-32 secrets; moat token stripped from SSE |
| Load verify | ✅ `ops/ws-load-verify.sh` 10×5 concurrent — BE p95=9ms, gbrain p95=2393ms, genius p95=1134ms |
| Restore drill | ✅ `ops/ws-restore-drill.sh` — F: + E: repos byte-identical probe restore |
| **P8·4 executors + UI** | ✅ Google OAuth + 4 moat executors + inline Connect on Settings/Email/Calendar + GCP copy-paste hints (`/setup-hint`). Redirect URI now **API-direct**. **Founder:** add both redirect URIs in GCP (see `docs/P8-GOOGLE-OAUTH-GCP.md`) then Connect Google. |
| **P8·5 capability matrix** | ✅ `ops/ws-capability-verify.py` 2026-06-11: 18 PASS — chat EN/JA · email+calendar mint→approve/reject (replay 409, fail-closed sans Google) · MHLW PDF ingest→chunks · GBrain index/search · RAG citations+verification · report gen · memory recall · vision (mmproj) · grading+exam mints · separation. Findings: JWT product-claim hardening (GA auth) · exams tool-use variance (prompt tune). |
| **P8·6 FORGE self-build** | ✅ LIVE: `agents/forge/` + `ops/ws-forge-cycle.sh` — North-Mini-Code codes a PM backlog task in a detached worktree, gates judge, PM merges. First proposal landed (amended): BE `npm run test` now runs typecheck first. 6 cycles of guardrail-verified iteration (all failures fail-closed, genius auto-restored every time). |
| **P8·7 UI elevation** | ✅ Billion-dollar bilingual pass (plan shimmering-moseying-lake): brand bugs fixed (Fraunces/Zen JA fonts NEVER rendered before — fontsource self-hosted; html lang; @theme/@layer gotchas) · hanko seal + elevation/motion/JA typography · chat history w/ BE-persisted transcripts · **AssistantDock (Gemini pattern) on email/files/brain/grading/exams/meetings** · Files+ingest pipeline (upload→sidecar→Node indexes GBrain) · Education grading + exams cockpits · Brain console · Meetings workspace — ZERO placeholder pages. Live-verified loops: JA grading (hanko-stamped), exam publish, meeting minutes on the real calendar, brain deep-link. Executors live for all 7 moat kinds. |

## ✅ P9·1 VOICE-MEETINGS SHIPPED (2026-06-11 EOD) — full chain E2E-verified
audio upload/record → ASR sidecar :8211 (kotoba-whisper JA char-perfect, ~1.2×RT CPU; guards 6/6) → transcript record + GBrain indexing (JA-searchable) → minutes via the moat (mint→approve→record, JA 議事録). Diarization: pyannote staged via ops/ws-asr-stage.sh; flips from 'unavailable' on sidecar restart. FE record button + transcript UI deployed. Memory v1 E2E also green same day (memories_used + 4/4 fact recall).

## ▶ NEXT — prioritized
2. **P9·2 page-agent mesh**: per-page agents communicating (hermes A2A/handoff adoption beyond current orchestrator role).
3. **P9·3 real datasets all formats** (docx/xlsx/pptx/images/scans/audio, JA+EN) → end-to-end testing through real ingest paths.
4. **Memory v2**: semantic tier (memory_facts + consolidation + GBrain mirror per docs/MEMORY-ARCHITECTURE.md).
5. **Founder items**: rotate CF tunnel token + Google client secret · locked restic passwords · brand engraving (P8) · Google app verification (lifts the Gmail quota that 429'd today — quota doctrine now in gmail.ts).
6. **Product split execution** (docs/ARCHITECTURE-PRODUCT-SPLIT.md steps 1–4, non-breaking).

**Live now:** https://shinrai.shristyverse.com · https://shinrai-api.shristyverse.com · loopback unchanged. Login: tenant `tenant-corp-0001` + Corporate (no password).

## How to continue
Implement → re-run gates (moat byte-parity, BE smokes, ingest/brain pytest, FE tsc) + chrome-devtools on the dev stack → commit → `git push origin main` (→ both remotes) → next step.

## Live now
- WS LLM stack: genius :8003 · embed :8220 · rerank :8221 (127.0.0.1, healthy).
- Mac dev stack: `BE npm run dev` (:3001) + `frontend npm run dev` (:3137) + `ops/genius-tunnel.sh` + hermes runtime recipe (STATUS prior section).
- Forgejo :3000 (loopback; Mac tunnel `ops/forge-tunnel.sh`).

## Founder decisions locked (no re-asking — PM authority)
NO TIERS · AGPL gap accepted · graph eval-gated (degraded RAG shipped) · one hermes runtime per tenant×product · P4·6 recall baseline accepted (threshold recalibration deferred to P5/P6 real scans) · metadata-only brand engraving.
