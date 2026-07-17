---
title: Testing & Verification Gates
tags:
  - developers
  - testing
  - gates
---

# Testing & Verification Gates

SHINRAI's quality bar is a ladder: **unit → contract/mutant → service eval → browser
smoke on the live app**. A change is done when its rung of the ladder is green, not when
it compiles.

## Per-surface gates

| Surface | Command | What it proves |
|---|---|---|
| BE | `cd projects/shinrai/BE && npm run typecheck && npm run test:unit` | types + moat HMAC, nsDb separation, auth, executors (`tests/unit/*.test.mts`) |
| BE smoke | `npm run test:*` targets (`tests/*.smoke.mjs`) | store, separation, moat-loop, brain-grounding, sync, triage, full turn |
| FE | `cd frontend && npm run typecheck && npm run test:unit` | node-test units: factoryIr, pageAgentMoat, product_routes, sessionAuth, turnReducer, … |
| GBrain | `cd brain && uv run pytest` | search, separation, honest degrade, graph gate, memory, guards (DI fakes — no live models needed) |
| Ingest | `cd ingest && uv run pytest` | chunker/coords/guards units, contract snapshot, **banned-deps AST gate**, golden bbox overlays (`tests/goldens/*.png`) |
| ASR | `cd asr && uv run pytest` | guards + endpoint shape (no model download needed) |
| Factory kernel | `cd factory/kernel && uv run pytest -q` | IR validation, resolve, emitters, verify |
| Agents overlay | `cd agents && pytest shinrai/tests` | web gate, web research, skills |

## The special gates (don't work around them)

- **Moat byte-parity**: `moat/hmac/byte_parity_test.mjs` proves Node and Python sign
  identical bytes. Canonical-JSON formatting is load-bearing — the gate slices code out
  by markers; do not reformat those bodies.
- **Moat boot self-test**: the BE **crashes at boot** if mint+verify round-trip fails.
- **Ingest contract snapshot** (`tests/contract_v1.json`): frozen keys never reshape;
  new data is additive only.
- **Banned-deps AST gate** (`ingest/tests/test_banned_deps.py`): no egress libs in the
  gated tree.
- **Golden overlay harness** (`ingest/tests/overlay.py`): the only test that "sees" a
  wrong bbox coordinate convention — keep goldens updated with intent, never casually.

## Service evals (workstation, real engines)

| Eval | Command | Gate |
|---|---|---|
| Ingest JA quality | `ingest/eval/run_eval.py` against the live sidecar | char-bigram recall ≥ **0.907**; OCR ≤ 15 s/page |
| Factory IR/emit | `factory/eval/run_eval.py` | 5 golden IR fixtures parse + emit |
| Factory sketch e2e | `factory/eval/run_sketch_eval.py` | 14 synthetic handwritten fixtures; gates `ir,ocr,api,hybrid` |
| Factory benchmark | `factory/eval/factory_bench.py` | per-feature P/R/F1 + pipeline outcomes per model |
| EUD accuracy | `factory/eval/eud_accuracy.py` | facet scores (measured 65.8 % image-only, 12B stand-in) |

Details: [Evaluation → Benchmarks](../evaluation/benchmarks.md).

## Browser verification (the last rung)

Playwright smoke against the **live** app (workstation):

```bash
node ops/browser-1per-tier-verify.mjs      # one flow per product tier
node ops/browser-factory-tier-verify.mjs   # factory upload → ready via the real UI
```

The definition of done for product work is the browser proving the flow on the deployed
stack — not a unit test alone.

## Writing new tests

- Follow the DI-fake pattern (GBrain `tests/conftest.py`) rather than mocking HTTP
  internals — services expose `build_app(deps)` for exactly this.
- Separation tests are mandatory for any new ns-gated store: prove cross-tenant and
  cross-product reads return 404/empty.
- For Factory geometry: add a golden IR JSON + PNG to `eval/corpus` rather than
  asserting on floats inline.

## Related

- [Coding Guidelines](coding-guidelines.md) · [Adding a Service](adding-service.md)
- [Evaluation → Benchmarks](../evaluation/benchmarks.md) · [Evaluation → Metrics](../evaluation/metrics.md)
