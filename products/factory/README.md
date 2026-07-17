# SHINRAI Factory

Product key: `factory`.

| Surface | Entry point |
| --- | --- |
| FE | `FE/` - shared Next.js shell with Factory routes and CAD review UI |
| BE | `BE/` - shared Core BE with Factory cases, files, jobs, and artifact proxy |
| AI | `AI/` - shared agents/GBrain/ingest plus Factory CAD and vision modules |
| Docs and infrastructure | `Docs-Infra/` - Factory docs, platform docs, deploy, and operations |

Manufacturing truth is produced by structured evidence, SketchIR,
deterministic geometry, artifact compilation, and human release gates. Vision
models propose; they do not self-declare manufacturing readiness.

## Primary checks

```bash
ROOT="$(git rev-parse --show-toplevel)"
(cd "$ROOT/products/factory/FE" && npm run typecheck && npm run build)
(cd "$ROOT/products/factory/BE" && npm run typecheck)
(cd "$ROOT/products/factory/AI/cad-kernel" && uv run pytest -q)
"$ROOT/products/factory/AI/cad-kernel/.venv/bin/python" -m pytest -q \
  "$ROOT/products/factory/AI/vision/tests"
(cd "$ROOT/products/factory/AI/factory-api" && uv run --with pytest python -m pytest -q tests)
```
