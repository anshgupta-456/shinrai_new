# STATUS — SHINRAI rebuild · one-glance current state
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · last updated 2026-06-10
> **Read this first on resume.** Deep detail: AGENTS.md §0. Plan: ROADMAP.md.

## Where we are
Rebuilding SHINRAI from zero after the 2026-06-10 wipe — **better than before**: clean architecture,
survivability-first, one max-squeezed model, adversarially-verified at every layer.

## ✅ DONE (committed + pushed to GitHub `jaishy0x/SHINRAI` + on-prem Forgejo)
| Phase | What |
|---|---|
| **P0 salvage** | May-19 restic snapshot recovered; Codex 28-file harvest; references re-cloned |
| **P1 survivability** | Forgejo (on-prem git remote) · dual restic E:+F: daily · blast-radius rules · GitHub off-site backup |
| **P2 WS beast** | Rebuilt from zero as code (`ops/ws-bootstrap.sh`): docker+GPU, tooling, drive doctrine, campus-doctor 8/8 |
| **P2 models** | Gemma 4 26B-A4B QAT + 12B + mmprojs + bge-m3 + reranker + ASR downloaded, size-verified, archived to E: |
| **P2 LLM stack LIVE** | **SINGLE-GENIUS**: 26B-A4B QAT+mmproj does text+vision+voice, 256K ctx, unlimited thinking. Full stack **26.3/48GB**. embed+rerank up. TEXT+VISION verified live. |
| **P3 moat** | HMAC pair rebuilt + **hardened** (2 cross-lang vulns the adversaries found, fixed). **20/20 byte-parity + 6/6 anchor.** Frozen 10-member union. |
| **P4·2 event bus** | `events/protocol.ts` — 22-member append-only ShinraiEvent union (agent mesh + TRUST citations + moat surface), lockstep-guarded. |
| **P4·3 BE skeleton** | Express+TS, ns-gated stores (chats+files), SSE emitter, requireAuth. **Edu⟂Corp separation mutation-proven on BOTH dimensions** (18/18 live-HTTP attacks held). |
| **P4·4 hermes vendor + BE seam** | hermes @68a997f vendored + stripped 114M→17M (cloud providers/messaging/apps/tui/acp/datagen GONE; terminal/browser/tts/managed-gateway STUBBED; OpenRouter+models.dev+lazy-pip-install REMOVED fail-closed). SHINRAI overlay (SOUL.md + assistant persona). One HERMES_HOME per tenant×product (Edu⟂Corp by construction). BE `agentRuntime.ts` maps hermes `/v1/runs` SSE → ShinraiEvent bus; **turn.smoke 7/7 + LIVE e2e EN+JA against the 26B** (language mirror, session continuity, fail-closed 503, 404-as-separation). **NO TIERS — permanent** (DECISIONS #6). |
| **P4·5 the moat in the loop** | Built exactly to `docs/MOAT-IN-LOOP-PLAN.md`: ① `moat_signer.py` path-bound shim ② MOAT_SECRET plumbing (mk-home 6th arg + BE `moat.ts` boot self-test + doctor containment) ③ 10 mint-only tools (1:1 frozen union; `_mint` core: tenant from session contextvar, mint-then-self-verify, 3 fail-closed gates) ④ shinrai_* toolsets + product-gated home allow-lists + advisory mutating union ⑤ api_server additive `tool.result` frame + key-gated `user_id` tenant binding ⑥ agentRuntime validates fail-closed → ns-persists token BYTE-INTACT → emits `approval_draft` ⑦ approvals table w/ one-shot CAS ⑧ `/agent/approve` (CAS→verify, NEVER re-sign→ns cross-check→sole executor dispatch) + reject/list ⑨ **moat-loop.smoke 13/13 (mutants A–G incl. concurrency race; CAS + signer mutation drills RED-verified)** ⑩ **LIVE vs the real 26B**: JA email mint→approve→landed EXACTLY once→replay 409; EN calendar mint; foreign tenant/product walled; reject = no side effect; persona hardened (never claim a draft without minting — caught live, fixed, re-verified one-shot). |

| **P4·6 ingest sidecar (the bbox TRUST spine)** | Built exactly to `docs/INGEST-PLAN.md`, 11 steps, in `projects/shinrai/ingest/`. Hybrid engine: **LiteParse 2.0.7** text+bbox spine · **ODL 2.4.7** tables lane (hardened DIRECT-child JVM spawn — wheel's is timeoutless — + `-Xmx`/concurrency-sem, the ONE bottom-left→top-left flip in `coords.py`, fail-soft `[]`) · **PaddleOCR-jpn 2.10** behind LiteParse's `ocr_server_url` (OCR_API_SPEC server, `det_limit_side_len=2880`, polygon-forwarding, thread-locked, language-allowlisted = zero runtime egress) · chunker **lifted verbatim** from internal-rag. `POST /ingest` additive contract `{source_kind, chunks[], tables[], regions[], assets[]}`; sidecar NEVER embeds/writes-brain/egresses; ns fail-closed (defense-in-depth, Node owns the namespace). **THE HIGH pixel-cap finding CLOSED** (per-page budget now wired into the LIVE parse path + PIL ceiling). AGPL-clean (ghostscript is a Recommends excluded by `--no-install-recommends` — build-time assertion proves it; office/image funnel stays). **Gates: Mac pytest 93/93 (real LiteParse text lane + golden bbox overlays); mutants A–H RED-verified; adversarial-verify 20 findings (all survived refutation) → distinct defects FIXED (ledger `agents/ADVERSARIAL-VERIFY-P4S6.md`).** WS: both docker images build; real-engine eval RUNS (numbers below). |

## ▶ NEXT (P4 build ladder — DESIGN-V2-SYNTHESIS.md §3.2)
**⚠️ P4·6 RECALL GATE = FOUNDER-GATED (the INGEST-PLAN step-10 OPEN item, not a code bug).** The WS
JA char-bigram recall on the SYNTHETIC fixtures (rasterized-born-digital silver-GT — G0's own caveat
calls these artificial) lands BELOW the aspirational 0.907 threshold. Key facts: the 0.907 number came
from a DIFFERENT pre-wipe corpus; **G0's own best tuned measurement was 0.883 (< 0.907)**, so the
threshold was never met even by G0. A real dpi bug WAS found+fixed here (OCR render 150→300 dpi
materially raised recall). Per the plan: **do NOT improvise a second text lane — the spine-fallback /
threshold-recalibration is a founder decision, and genuine-scanned validation deepens at P5/P6 with
real datasets.** Measured baseline recorded in AGENTS.md §0 + `ingest/eval/last_eval_report.json`.

**P4·5b KAIZEN ✅ SHIPPED + LIVE-VERIFIED (2026-06-10, founder pulled forward).** `agents/kaizen/kaizen.py`
(+ `run-kaizen.sh`): the offline PROPOSE-ONLY improvement loop — reads run logs, asks the 26B what to
repair, pushes a `kaizen/<ts>` branch (built in a detached worktree; main NEVER touched) + a report under
`agents/kaizen/proposals/`. Guardrails verified 6/6: targets allow-listed to personas/SOUL/home-template
ONLY (moat/BE/hermes/traversal/absolute paths refused); fail-closed on unparseable output. **Live first
run: detected today's real incident from logs (the model claimed a calendar draft without calling the
tool + invented details) and proposed the persona fix → branch `kaizen/20260610-051359` pushed to both
remotes — ⏳ FOUNDER: review/merge that branch (the human-approval half of the loop).**
🔑 MODEL GOTCHA (hard-won): on open-ended review asks the 26B deliberates FOREVER (200k+ chars of
reasoning, never answers). FIX = `response_format: {"type":"json_object"}` on /v1/chat/completions —
thinks ~30k chars then emits clean JSON, finish=stop. Use the JSON grammar constraint for EVERY
structured synth call against the genius. Also: distill SSE transcripts before feeding (raw SSE = 90% noise).
Schedule: manual until P6; then WS cron (crontab line in run-kaizen.sh header).

**→ NEXT: P4·7 GBrain** (degraded-mode RAG first — chunk store + Sudachi FTS5 shadow + dense/BM25 RRF →
rerank `/search`; the ingest `/ingest` contract feeds it; graph tables behind an env gate until the
golden eval passes) → P4·8 FE shell (Next.js, brand, chrome-verify) → P4·9 TRUST chain (bbox overlays,
the `coords.py` canonical boxes surface here) → P4·10 persona mesh + Education grading.
P4·6 ingest is BUILT + adversary-hardened; its recall gate is the founder decision noted above.
Then P5 datasets · P6 deploy+verify on the live domain · P7/P8 hardening + GA.

**Live-domain reality check (founder asked 2026-06-10): `shinrai.shristyverse.com` stays DOWN until P6/P7
deploy; there is NO FE until P4·8 — human-style chrome-devtools verification of the product becomes possible
at P4·8, mandatory at P7. What IS verified live today: the full moat-in-loop chain against the real 26B.**

## How to continue
Implement → re-run the gates (moat byte-parity, BE tsc + smokes) + chrome-devtools on the live app →
commit → `git push origin main` (→ both remotes) → next step. Never skip the adversarial verify on
moat/separation/security-critical work.

## Live now
- WS LLM stack: genius :8003 (26B+mmproj, model id `shinrai-genius`) · embed :8220 · rerank :8221 (all 127.0.0.1, healthy).
- Forgejo :3000 (loopback; Mac tunnel `ops/forge-tunnel.sh`). Domain `shinrai.shristyverse.com` = DOWN until P6 product deploy.
- hermes runtime: `agents/runtime/mk-home.sh` + `run-api-server.sh` boot one loopback api_server per tenant×product (key-required). Mac dev: `ops/genius-tunnel.sh` → 26B on localhost:8003.
- Mac live-e2e recipe (P4·5·10, repeatable): genius-tunnel → `mk-home.sh /tmp/shinrai-homes/dev-corp corporate http://127.0.0.1:8003/v1 8801 "" <devsecret>` → `run-api-server.sh` → `BE/tests/live-e2e-server.mts` (real app + logging sink, env: SHINRAI_MOAT_SECRET + RUNTIME_URL/KEY_CORPORATE). Dev MOAT_SECRET is ephemeral (/tmp); the PRODUCTION secret remains FOUNDER-provisioned at P6 deploy (runtime .env + Core SHINRAI_MOAT_SECRET, never in git).

## Founder decisions locked (no re-asking — PM authority)
NO TIERS — one model, permanently (LFM2.5 + 12B + the tier abstraction all removed; DECISIONS #6) · AGPL gap accepted (no PyMuPDF/Ghostscript) · graph eval-gated (degraded RAG ships first) ·
one hermes runtime per tenant×product · metadata-only brand engraving. (docs/DECISIONS-2026-06-10.md)
