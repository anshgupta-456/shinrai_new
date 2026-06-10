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

## ▶ NEXT (P4 build ladder — DESIGN-V2-SYNTHESIS.md §3.2)
**→ P4·4: vendor hermes-agent** (plan: `docs/HERMES-VENDOR-PLAN.md`) — strip per the drop-list, point its
`custom` provider at the live genius (`llm-genius:8080/v1`), trim `api_server` to loopback, wire the BE
adapter mapping hermes `/v1/runs` SSE → the ShinraiEvent bus. **Goal: one persona answers a real chat turn
end-to-end against the live 26B.**

Then: P4·5 mint-only write tools (moat in the loop, mutation-proven) → P4·6 ingest sidecar (LiteParse+ODL+
PaddleOCR, bbox TRUST chain) → P4·7 GBrain (degraded-mode RAG first) → P4·8 FE shell (Next.js, brand, chrome-
verify) → P4·9 TRUST chain (bbox overlays) → P4·10 persona mesh + Education grading.
Then P5 datasets · P6 deploy+verify on the live domain · P7/P8 hardening + GA.

## How to continue
Implement → re-run the gates (moat byte-parity, BE tsc + smokes) + chrome-devtools on the live app →
commit → `git push origin main` (→ both remotes) → next step. Never skip the adversarial verify on
moat/separation/security-critical work.

## Live now
- WS LLM stack: genius :8003 (26B+mmproj) · embed :8220 · rerank :8221 (all 127.0.0.1, healthy).
- Forgejo :3000 (loopback; Mac tunnel `ops/forge-tunnel.sh`). Domain `shinrai.shristyverse.com` = DOWN until P6 product deploy.

## Founder decisions locked (no re-asking — PM authority)
NO TIERS — one model, permanently (LFM2.5 + 12B + the tier abstraction all removed; DECISIONS #6) · AGPL gap accepted (no PyMuPDF/Ghostscript) · graph eval-gated (degraded RAG ships first) ·
one hermes runtime per tenant×product · metadata-only brand engraving. (docs/DECISIONS-2026-06-10.md)
