# SHINRAI Workspace

SHINRAI is an on-prem, bilingual agentic workspace for Japanese enterprises.
This repository is organized as one deployable monorepo with explicit domain
entrypoints under `domains/` and product ownership entrypoints under `projects/`.

> **New engineer?** Start with the documentation site — see
> [Documentation (MkDocs)](#documentation-mkdocs) below. It covers architecture,
> pipelines, APIs, deployment, and per-service guides, generated from this codebase.

The product folders under `projects/` are the canonical human-facing layout.
The lowercase `products/`
tree remains as a compatibility view for existing scripts and older branches.

## Product Entry Points

Use `projects/` when working on one sellable SHINRAI product:

- `projects/Corporate/` - Corporate workspace ownership entrypoints.
- `projects/Education/` - Education workspace ownership entrypoints.
- `projects/Factory/` - pinned Open Design engine for the standalone Factory application.

Corporate and Education expose five ownership surfaces: `FE`, `BE`, `AI`,
`Infra`, and `Docs`. Factory is intentionally different: its engine is the
exact upstream git submodule and the SHINRAI edition stays under
`deploy/factory-open-design/`, `ops/`, and `docs/`. Run
`ops/verify-project-layout.sh` after changing this structure.

The clean Factory baseline exposes Drawing review, Design workspace, and
Engineering review only. All outputs remain editable and non-manufacturing.
Downstream concept activation and human-decision persistence are disabled until
issue #22 provides an isolated human-approval signer with complete evidence
binding.

## Domain Entry Points

Use `domains/` for day-to-day project management and code review:

- `domains/ai-appliance/` - model gateway, serving stack, appliance profiles.
- `domains/backend/` - Core BE, moat, approval execution, shared protocol.
- `domains/frontend/` - Next.js product shell and UI/UX system.
- `domains/rag-ingest/` - GBrain, document ingest, ASR, citation evidence.
- `domains/agent-runtime/` - Hermes runtime homes, SHINRAI tools, agent memory.
- `domains/infra-ops/` - deploy, tunnels, backups, smoke scripts.
- `domains/docs-pm/` - architecture, roadmap, client-readiness docs.
- `domains/qa-evals/` - eval data, smoke tests, browser verification.

The domain folders are compatibility entrypoints. They point to the current
source locations so builds and deploy scripts keep working while the project is
managed by clean areas.

See `docs/PROJECT-OPERATING-MODEL.md` for labels, ownership, PR rules, and
verification gates.

## Documentation (MkDocs)

The engineering documentation is a searchable [MkDocs Material](https://squidfunk.github.io/mkdocs-material/)
site defined by `mkdocs.yml` at the repo root, with all pages under `docs/`.
It documents the architecture (C4), every service, the pipelines (RAG, ingest,
Factory drawing→CAD, chat), API references with curl examples, deployment,
evaluation harnesses, and Architecture Decision Records.

### View the docs locally

```bash
# one-time install (any Python 3.11+)
pip install -r requirements-docs.txt

# live-reload dev server at http://127.0.0.1:8000
mkdocs serve
```

`mkdocs serve` watches `docs/` and `mkdocs.yml` and hot-reloads on save.

### Build the static site

```bash
mkdocs build --strict   # outputs to ./site (gitignored); --strict fails on broken links
```

The `site/` folder is self-contained static HTML — serve it from any web server
(on-prem friendly, no external calls except the Mermaid JS asset; pin/vendor it
for fully offline sites).

### Where to start reading

| You want to… | Read |
|---|---|
| Understand the system | `docs/getting-started/` → `docs/architecture/overall-system.md` |
| Run it locally | `docs/getting-started/development-setup.md` |
| Binding design records | MkDocs **Design records** (`docs/ARCHITECTURE.md`, `docs/PRODUCT-DESIGN.md`, RAG as-built) |
| Model roles / SKU packs | `docs/superpowers/specs/` and `docs/superpowers/plans/` |
| Work on the Factory drawing→CAD pipeline | `docs/pipelines/factory.md` |
| Call an API | `docs/api/` |
| Deploy / operate | `docs/deployment/` |
| Know why it is built this way | `docs/adr/` |

### Editing the docs

- Pages are plain Markdown with Material extensions (admonitions, tabs, Mermaid
  diagrams in ` ```mermaid ` fences). Add a page under the right `docs/<section>/`
  and register it in the `nav:` block of `mkdocs.yml`. Every `docs/**/*.md` file
  except `_includes/` must appear in `nav:` (`mkdocs build --strict`).
- Update the relevant page **in the same PR** as a behavior change.
- Never guess: if the implementation is unclear, add a
  `!!! warning "TODO – requires architectural clarification"` admonition instead.
- Verify before pushing: `mkdocs build --strict` must pass with zero warnings.
