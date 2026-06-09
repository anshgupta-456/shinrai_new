# projects/shinrai — the SHINRAI product (corporate + education)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Two products, one ns-separated codebase. Design: ../../docs/PRODUCT-DESIGN.md + DESIGN-V2-SYNTHESIS.md.
> Build ladder: DESIGN-V2-SYNTHESIS.md §3.2 (10 steps). This repo pushes to Forgejo from commit 1.

## Layout (filling in per the P4 ladder)
- `moat/hmac/` — ✅ HMAC pair (approvals.py ⇄ agentApprovals.ts), 20/20 byte-parity + 6/6 anchor.
  Public types in `agentApprovals.types.ts` (strict-clean); sliced bodies are parity-gated raw JS.
- `events/protocol.ts` — ✅ the typed event bus (22 members, append-only, assertShinraiEvent guard).
- `BE/` — Express+TS core (next).
- `frontend/` — Next.js + Tailwind v4, odysseus-informed shell.
- `agents/` — the hermes soul (vendored @68a997f, mint-only write tools).
- `ingest/` — doc-ingest sidecar (LiteParse+ODL+PaddleOCR, bbox TRUST chain).
- `brain/` — GBrain (graph + PPR + FTS5 + rerank).

## Gates
- `cd moat/hmac && node byte_parity_test.mjs` → 20/20 ; `node save_generator_byte_parity_test.mjs` → 6/6
- `npx tsc -p tsconfig.json` (app, strict) → clean ; `npx tsc -p moat/tsconfig.json` (moat, parse) → clean
