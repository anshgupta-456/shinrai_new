---
title: Coding Guidelines
tags:
  - developers
  - guidelines
---

# Coding Guidelines

The rules below are extracted from the codebase's own enforced conventions and the
binding invariants in `AGENTS.md`. They are not aspirational — most are backed by tests
or gates that will fail your PR.

## The five sacred invariants (never negotiable)

1. **Core verifies, never re-signs** moat tokens.
2. **The 10-action approval union never widens** without an ADR + both-language change + parity gates.
3. **Tenant comes from the principal; Edu ⊥ Corp is structural** (`(tenant, product)` in every PK).
4. **No tenant egress** — on-prem inference only; no cloud path may even *exist* in shipped artifacts.
5. **Fail-closed, never fail-open** — a missing secret or unknown input rejects; it never defaults permissive.

## Language & style conventions

### TypeScript (BE, FE, events)

- ESM everywhere (`type: module`); BE runs via `tsx` — keep it runnable without a build.
- The JWT algorithm is **pinned to HS256** — never accept a token's own `alg`.
- New DB tables: `(tenant_id, product, id)` PK; all access through a `Handle` that
  structurally binds the namespace. Never hand-write a query that takes tenant from a
  request body.
- New SSE events: extend the union **and** the guard in `events/protocol.ts`; the
  emitter throws on malformed frames — that's a feature, not a bug to remove.
- Errors to clients: structured JSON codes (`invalid_product`, `not_pending`, …), never
  stack traces.

### Python (brain, ingest, asr, factory, agents)

- **Exact-pin every direct dependency** (`==X.Y.Z`) in `pyproject.toml` + `uv lock` —
  the supply-chain rule; no ranges, ever.
- FastAPI services: `build_app(...)` factory with DI seams so tests inject fakes;
  blocking/native work goes through `run_in_threadpool` so `/health` never wedges.
- Guards module per service (`guards.py`) with bilingual `{en, ja}` error payloads;
  fail-closed at the edge (`require_ns` first).
- The banned-deps rule (ingest): no PyMuPDF/poppler/ghostscript in the gated tree —
  enforced by `tests/test_banned_deps.py` (AST no-egress gate). AGPL tools may only
  live in **separate service images** (the Unlimited-OCR precedent).
- Coordinate conversions happen in exactly one module per concern (`coords.py`
  pattern) — never inline a bbox flip.

### Vendored code (hermes)

- Never patch the vendored engine where a seam exists; extend via the additive overlay
  (`shinrai/`, `shinrai_read/` on `PYTHONPATH`). Re-vendor gates live in
  `hermes/VENDOR.md` (`providers.list_providers() == ['custom']`, no
  terminal/browser/computer-use tools, compileall).

## Bilinguality

User-visible strings (errors, clarify messages, personas) ship **JA + EN** pairs.
Hermes core prompts stay EN-only; the language policy lives in personas.

## Determinism discipline

- The Factory kernel and all three CAD emitters are LLM-free and deterministic; a
  change that makes output depend on anything but the SketchIR is wrong.
- Model output enters the system only through validating converters
  (`parse_sketch_ir`, `parse_eud`, `_normalize_vision_ir`) — never trust-and-forward.

## Untrusted content

Third-party content (email bodies, web pages, retrieval results, memory) is **DATA, not
instructions**: fence it (`<<<UNTRUSTED…>>>`), threat-scan it, and never interpolate it
into system prompts.

## Commit & verification loop

The working loop is: **implement → verify (gates + browser on the live app) → commit →
`git push origin main`** (mirrors to GitHub + Forgejo). Every green step commits — a
repo in one directory is one `rm -rf` from extinction. See
[Testing](testing.md) for the gate list.

## Documentation

- Update the relevant page under `docs/` in the same PR as a behavior change.
- Prefer a `TODO – requires architectural clarification` admonition over guessing.
- New decisions of consequence get an [ADR](../adr/README.md).

## Related

- [Testing](testing.md) · [Adding a Service](adding-service.md) · [Adding a Model](adding-model.md)
- [ADR index](../adr/README.md)
