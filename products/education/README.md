# SHINRAI Education

Product key: `education`.

| Surface | Entry point |
| --- | --- |
| FE | `FE/` - shared Next.js shell with Education routes |
| BE | `BE/` - shared Core BE with product-bound authorization |
| AI | `AI/` - agents, GBrain, and document ingest |
| Docs and infrastructure | `Docs-Infra/` - product docs, platform docs, deploy, and operations |

Education and Corporate share implementation but never share tenant data,
memory, files, approvals, or GBrain namespaces.

## Primary checks

```bash
ROOT="$(git rev-parse --show-toplevel)"
(cd "$ROOT/products/education/FE" && npm run typecheck && npm run build)
(cd "$ROOT/products/education/BE" && npm run typecheck)
(cd "$ROOT/products/education/AI/gbrain" && uv run pytest -q)
(cd "$ROOT/products/education/AI/ingest" && uv run pytest -q)
```
