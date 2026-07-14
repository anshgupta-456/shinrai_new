---
title: Adding a Service
tags:
  - developers
  - services
  - sidecar
---

# Adding a Service

SHINRAI grows by **sidecars**: small, single-purpose FastAPI services that Core BE
orchestrates. Ingest, ASR, render, compile, mesh, and the OCR servers all follow one
pattern — copy it.

## The sidecar pattern (follow ingest/asr)

```mermaid
graph LR
    BE[core-be] -->|HTTP, service name on shinrai-net| SVC[your sidecar :PORT]
    SVC --> ENG[engine work in run_in_threadpool]
    SVC -.->|NEVER| BRAIN[GBrain writes]
    SVC -.->|NEVER| NET[external network]
```

A sidecar:

- **does one thing** (parse, transcribe, render…), stateless where possible;
- **never embeds, never writes the brain, never egresses** — persistence and
  orchestration are the BE's job;
- **fails closed at the edge, soft in the lanes** (guards reject bad input; optional
  enrichment degrades to nothing).

## Checklist

1. **Scaffold** `projects/shinrai/<name>/`:
   - `pyproject.toml` with **exact-pinned** deps + `uv.lock`; Python `>=3.11,<3.14`.
   - `<pkg>/server.py` with `build_app(...)` (DI seams for tests) + module-level `app`.
   - `<pkg>/guards.py` — `require_ns` first (tenant_id + product
     `{corporate,education,factory}`, fail-closed 422), size/extension caps, bilingual
     `{en, ja}` errors via a `GuardRejection` handler.
   - `GET /health` that never awaits engine work (threadpool discipline).
2. **Containerize**: `python:3.12-slim-bookworm`, non-root user, models/data mounted
   read-only, deps exported from `uv.lock`. Publish **loopback-only**
   (`127.0.0.1:PORT:PORT`) and join `shinrai-net` so `core-be` reaches you by name.
3. **Pick a port** in the 82xx range that's free (see the
   [port table](../deployment/configuration.md#ports-canonical)) and register it there.
4. **Wire the BE**: an env var (`SHINRAI_<NAME>_URL`), a thin client or proxy route
   under `/agent/*` behind `requireAuth`, and an explicit failure mode — decide
   fail-closed (503, like ASR) or fail-soft (degrade, like Unlimited-OCR) **per lane**
   and document it.
5. **Compose**: add the service to the relevant compose file (or its own +
   `shinrai-net` external, like ingest) with a healthcheck.
6. **Tests**: guard units + endpoint-shape tests that need no real engine
   (the ASR `tests/test_guards.py` pattern), plus a WS eval script if quality-bearing.
7. **License hygiene**: GPL/AGPL engines get their **own image** (OpenSCAD render,
   Unlimited-OCR precedents) — never into a gated tree. Add `THIRD-PARTY-LICENSES.md`.
8. **Docs**: a page under `docs/services/`, an entry in `mkdocs.yml` nav, the env vars
   in [Configuration](../deployment/configuration.md), and a folder `README.md` that
   answers "what does this do?" in five minutes.

## Node route instead of a sidecar?

If it's pure orchestration/state (no native engine), it belongs **in** the BE: an
`xRouter()` mounted under `/agent` in `app.ts`, ns-gated storage via a new table with
`(tenant_id, product, id)` PK — see
[Backend → Extension points](../architecture/backend.md#extension-points).

## Worked example to imitate

The ASR sidecar is the cleanest template: fail-closed guards, threadpooled engine, a
single global engine lock, read-only model mount, zero egress flags, graceful
degradation for optional capability (diarization). Read
`projects/shinrai/asr/shinrai_asr/server.py` end to end before writing your own.

## Related

- [Services index](../services/backend.md) · [Coding Guidelines](coding-guidelines.md)
- [Testing](testing.md) · [Deployment → Docker](../deployment/docker.md)
