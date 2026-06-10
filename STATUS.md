# STATUS — SHINRAI rebuild · one-glance current state
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · last updated 2026-06-10
> **Read this first on resume.** Deep detail: AGENTS.md §0. Plan: ROADMAP.md.

## Where we are
Rebuilding SHINRAI from zero after the 2026-06-10 wipe — **better than before**: clean architecture,
survivability-first, one max-squeezed model, adversarially-verified at every layer.

**P4 build ladder steps 7–10 SHIPPED on main** (GBrain · FE shell · TRUST verifier · persona mesh skeleton).
**P5 MERGED to `main` (2026-06-10). P6 product deploy LIVE on WS loopback — verified 14/14.**
**→ NEXT: cloudflared / live domain · chrome-devtools full-stack · P7/P8 hardening + GA.**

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

## ▶ P6 progress (WS loopback LIVE 2026-06-10)
| Item | Status |
|---|---|
| `ws-product-deploy.sh` | ✅ FE :3137 · BE :3001 · GBrain :8210 · Ingest :8209 · runtimes :8801/:8802 |
| `SHINRAI_MOAT_SECRET` | ✅ Auto-generated in `~/.shinrai/product.env` on WS (same value → runtime homes `MOAT_SECRET` + BE container) |
| `ws-full-verify.sh` | ✅ 14/14 ALL GREEN (genius 256K KV, product smoke) |
| Live domain | ⏳ `shinrai.shristyverse.com` still needs cloudflared cutover |

## ▶ NEXT (P6 finish → P8)
- **P6** — cloudflared tunnel to loopback :3137; chrome-devtools full-stack on live domain.
- **P7/P8** — Security pass · brand engraving · load verify · restore drill · GA.

**Live-domain reality check:** `shinrai.shristyverse.com` stays DOWN until P6 deploy. Mac dev: BE :3001 + FE :3137 (proxy `/agent/*` → BE). Chrome-verify mandatory at P7.

## How to continue
Implement → re-run gates (moat byte-parity, BE smokes, ingest/brain pytest, FE tsc) + chrome-devtools on the dev stack → commit → `git push origin main` (→ both remotes) → next step.

## Live now
- WS LLM stack: genius :8003 · embed :8220 · rerank :8221 (127.0.0.1, healthy).
- Mac dev stack: `BE npm run dev` (:3001) + `frontend npm run dev` (:3137) + `ops/genius-tunnel.sh` + hermes runtime recipe (STATUS prior section).
- Forgejo :3000 (loopback; Mac tunnel `ops/forge-tunnel.sh`).

## Founder decisions locked (no re-asking — PM authority)
NO TIERS · AGPL gap accepted · graph eval-gated (degraded RAG shipped) · one hermes runtime per tenant×product · P4·6 recall baseline accepted (threshold recalibration deferred to P5/P6 real scans) · metadata-only brand engraving.
