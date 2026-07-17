# SHINRAI Corporate

Product key: `corporate`.

| Surface | Entry point |
| --- | --- |
| FE | `FE/` - shared Next.js shell with Corporate routes |
| BE | `BE/` - shared Core BE with product-bound authorization |
| AI | `AI/` - agents, GBrain, ingest, and meeting ASR |
| Docs and infrastructure | `Docs-Infra/` - product docs, platform docs, deploy, and operations |

Runtime separation is enforced by the authenticated product context and tenant
namespace. Shared source is deliberate; shared data is forbidden.

## Primary checks

```bash
ROOT="$(git rev-parse --show-toplevel)"
(cd "$ROOT/products/corporate/FE" && npm run typecheck && npm run build)
(cd "$ROOT/products/corporate/BE" && npm run typecheck)
(cd "$ROOT/products/corporate/AI/gbrain" && uv run pytest -q)
(cd "$ROOT/products/corporate/AI/ingest" && uv run pytest -q)
```
