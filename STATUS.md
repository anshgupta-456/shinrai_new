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

## ▶ NEXT (P4 build ladder — DESIGN-V2-SYNTHESIS.md §3.2)
**→ P4·5: the moat inside the loop — DESIGN DONE, BUILD NEXT. Build plan: `docs/MOAT-IN-LOOP-PLAN.md`**
(3-architect judged design, investigated against the live vendored code). Architecture (preserves sacred
invariant #1): **mint-in-agent → additive `tool.result` SSE frame → Core persists draft → landing SOLELY
via Core `POST /agent/approve` with an atomic one-shot CAS.** The genius MINTS the HMAC token; Core VERIFIES
byte-intact and NEVER re-signs; the side effect physically cannot occur in the agent process. 10 ordered
build steps + a 7-mutant mutation-proof spec are in the plan doc. **Build step 1 = `agents/shinrai/moat_signer.py`**
(path-bound importlib shim to the byte-intact moat). FOUNDER NOTE: the design keeps invariant #1 intact (it
rejected "Core-mints" precisely because that would need a founder-gated #1 rewrite); the one carried risk is
MOAT_SECRET living in the agent env — mitigated, escalation path documented.

Then: P4·6 ingest sidecar (LiteParse+ODL+PaddleOCR, bbox TRUST chain) → P4·7 GBrain (degraded-mode RAG
first) → P4·8 FE shell (Next.js, brand, chrome-verify) → P4·9 TRUST chain (bbox overlays) → P4·10 persona
mesh + Education grading.
Then P5 datasets · P6 deploy+verify on the live domain · P7/P8 hardening + GA.

## How to continue
Implement → re-run the gates (moat byte-parity, BE tsc + smokes) + chrome-devtools on the live app →
commit → `git push origin main` (→ both remotes) → next step. Never skip the adversarial verify on
moat/separation/security-critical work.

## Live now
- WS LLM stack: genius :8003 (26B+mmproj, model id `shinrai-genius`) · embed :8220 · rerank :8221 (all 127.0.0.1, healthy).
- Forgejo :3000 (loopback; Mac tunnel `ops/forge-tunnel.sh`). Domain `shinrai.shristyverse.com` = DOWN until P6 product deploy.
- hermes runtime: `agents/runtime/mk-home.sh` + `run-api-server.sh` boot one loopback api_server per tenant×product (key-required). Mac dev: `ops/genius-tunnel.sh` → 26B on localhost:8003.

## Founder decisions locked (no re-asking — PM authority)
NO TIERS — one model, permanently (LFM2.5 + 12B + the tier abstraction all removed; DECISIONS #6) · AGPL gap accepted (no PyMuPDF/Ghostscript) · graph eval-gated (degraded RAG ships first) ·
one hermes runtime per tenant×product · metadata-only brand engraving. (docs/DECISIONS-2026-06-10.md)
