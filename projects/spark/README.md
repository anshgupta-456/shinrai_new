# SHINRAI Spark Runtime

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The **stateless GPU compute plane**. Spark owns computation and nothing else: no document, chat,
embedding, or user setting outlives the request that produced it. All permanent state belongs to the
Desktop Runtime. Spark is disposable by design — losing it must cost availability, never data.

Design of record: [`docs/implementation/spark-runtime-phase1.md`](../../docs/implementation/spark-runtime-phase1.md)

## Status — Phase 1, the foundation

Phase 1 builds the frame that later phases fill. It deliberately contains **no** inference, CUDA,
models, OCR, embeddings, reranker, Desktop, or Hermes code. What it does contain is the set of
seams those things must fit through, plus the contracts that keep them honest.

| Step | State |
|---|---|
| 1 — repo skeleton, tool config, CI, package tree | ✅ done |
| 2–17 | see §15 of the design |

The exit gate for the milestone is §8.2 of the design: a request traversing gateway → scheduler →
admission → router → a null runner, with no GPU involved.

## Layout

```text
src/spark/
  common/         vocabulary: ids, units, errors, cancellation, clock, RequestContext
  interfaces/     Protocols only — the seam that makes the plugin system real
  config/         untyped environment → one typed, validated Settings tree
  observability/  logging, redaction, metrics, decision records, correlation
  health/         probes, registry, worst-of rollup
  hostguard/      the only module that may inspect the host OS
  memory/         budget authority and KV arithmetic, GPU-independent
  models/         model identity: what exists, which alias points where, what state
  plugins/        how a runner is reached, and whether it conforms
  scheduler/      ordering, fairness, admission, routing — one loop, one authority
  gateway/        the only module that knows about HTTP
  bootstrap/      the composition root — the only module importing concrete classes
```

Each package's `__init__.py` states its single responsibility and its prohibition. Those docstrings
are the primary documentation; this README only indexes them.

> **Naming note.** The design document calls the host-access module `platform/`. It ships as
> `hostguard/` so that no module in this tree reads like the standard-library `platform`. The name
> also states the job: it guards host invariants and fails closed.

## Working on it

```bash
uv sync                      # provisions Python 3.12 and the pinned toolchain
uv run ruff format .         # format
uv run ruff check .          # lint
uv run mypy                  # types (strict, plus extra error codes)
uv run lint-imports          # the architecture contracts
uv run pytest                # tests
```

`uv sync --locked` is what CI runs; it fails if `uv.lock` has drifted from `pyproject.toml`.

## The contracts

Four things are machine-checked so they cannot decay into comments:

1. **Layering** — six `import-linter` contracts in `pyproject.toml` encode §6 of the design. Only
   `bootstrap` may import a concrete class; `interfaces` imports `common` and nothing else; HTTP is
   confined to `gateway`; structlog and Prometheus are confined to `observability`; host access is
   confined to `hostguard`; settings are injected, never imported.
2. **No GPU in Phase 1** — a contract forbids `torch`, `vllm`, `transformers`, `llama_cpp`,
   `pynvml`, `cupy`, and `numpy` outright. If one appears, Phase 1 has silently become Phase 2 and
   the memory interface was never proven GPU-independent.
3. **The approved package set** — `tests/architecture/test_package_layout.py` fails if a layer is
   deleted or a thirteenth appears, so the design has to change before the tree does.
4. **Exact pins** — every direct dependency is `==X.Y.Z`, matching the doctrine in `ingest/`,
   `brain/`, and `agents/hermes/`. A new version arrives only via a deliberate bump plus `uv lock`.
   GitHub Actions are pinned to commit SHAs for the same reason.

## What Phase 1 is not

It produces no user-visible feature, and that is the point: it is the last moment at which the
memory, scheduling, and plugin boundaries can be moved cheaply. Full non-goals are in §16 of the
design.
