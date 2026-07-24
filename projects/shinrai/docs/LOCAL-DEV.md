# Local development

## Backend (`BE/`)

```bash
cd projects/shinrai/BE
npm install
export SHINRAI_DB_PATH=/tmp/shinrai-dev.db
export SUPABASE_JWT_SECRET=dev-secret-at-least-32-characters-long
npm run dev
```

Default port: **3001**.

## Frontend (`frontend/`)

```bash
cd projects/shinrai/frontend
npm install
export CORE_API_PROXY_TARGET=http://127.0.0.1:3001
npm run dev
```

Default port: **3137**. Rewrites `/agent/*` to the BE.

## Optional services

| Service | Env | Purpose |
|---------|-----|---------|
| GBrain | `SHINRAI_BRAIN_URL=http://127.0.0.1:8212` | Brain search + grounding |
| Agent runtime | `SHINRAI_AGENT_RUNTIME_URL_*` | Live assistant turns |
| LLM stack | compose in `deploy/` | Genius + fast-lane on WS |

Full production layout: workstation `ops/ws-product-deploy.sh` on `shristyverse-win`.
