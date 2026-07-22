# Local development

## One-time env setup

### Backend (`BE/`)

```bash
cd projects/shinrai/BE
copy .env.example .env   # Windows
# edit .env — add GOOGLE_OAUTH_CLIENT_ID + GOOGLE_OAUTH_CLIENT_SECRET
```

Key vars in `BE/.env`:

| Variable | Example | Used by |
|----------|---------|---------|
| `PORT` | `3001` | Core-BE listen port |
| `SHINRAI_API_PUBLIC_ORIGIN` | `http://127.0.0.1:3001` | OAuth redirect auto-build |
| `CORS_ORIGIN` | `http://127.0.0.1:3137` | Browser CORS |
| `GOOGLE_OAUTH_*` | GCP client id/secret | Email + Calendar connect |

`GOOGLE_OAUTH_REDIRECT_URI` is **optional** — defaults to  
`${SHINRAI_API_PUBLIC_ORIGIN}/agent/oauth/google/callback`.

### Frontend (`frontend/`)

```bash
cd projects/shinrai/frontend
copy .env.example .env.local   # Windows
```

Key vars in `frontend/.env.local`:

| Variable | Example | Used by |
|----------|---------|---------|
| `CORE_API_PROXY_TARGET` | `http://127.0.0.1:3001` | Next rewrites `/agent/*` |
| `NEXT_PUBLIC_SHINRAI_API_BASE` | `http://127.0.0.1:3001` | Email, Calendar, OAuth, ingest |
| `NEXT_PUBLIC_SHINRAI_APP_ORIGIN` | `http://127.0.0.1:3137` | OAuth setup hints |
| `SUPABASE_JWT_SECRET` | same as BE | Dev login |

**Change the port once in both `.env` files** — all surfaces pick it up.

## Run

### Backend

```bash
cd projects/shinrai/BE
npm install
npm run dev
```

Default port: **3001**.

### Frontend

```bash
cd projects/shinrai/frontend
npm install
npm run dev
```

Default port: **3137**. Restart after any `.env.local` change.

## Verify

```bash
curl http://127.0.0.1:3001/health
```

Open **http://127.0.0.1:3137/corporate/email** or **/corporate/calendar** — Connect uses the env-configured API base.

## Optional services

| Service | Env | Purpose |
|---------|-----|---------|
| GBrain | `SHINRAI_BRAIN_URL=http://127.0.0.1:8212` | Brain search + grounding |
| Agent runtime | `SHINRAI_AGENT_RUNTIME_URL_*` | Live assistant turns |
| LLM stack | compose in `deploy/` | Genius + fast-lane on WS |

Full production layout: workstation `ops/ws-product-deploy.sh` on `shristyverse-win`.
