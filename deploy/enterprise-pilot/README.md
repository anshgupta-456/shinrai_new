# Enterprise pilot deploy artifacts
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## Contents

| Path | Role |
|---|---|
| `docker-compose.era-b.yml` | Overlay: SIL token, flags, healthchecks, no FastLane |
| `.env.example` | Required secrets + Era B URLs |
| `nginx/shinrai.conf` | TLS FE + API (SSE-safe) |
| `caddy/Caddyfile` | Alternate RP |
| `systemd/shinrai-h200-tunnel.service` | Tunnel unit |
| `systemd/shinrai-hermes-corporate.service` | Legacy Corporate :8801 example |
| `ops/systemd/shinrai-hermes@.service` | Client-site per-SKU unit (`enable shinrai-hermes@education`) |

## Bring-up

```bash
# 1) H200 AI plane healthy
# 2) Tunnels
bash ops/h200-spark-laptop-tunnel.sh

# 3) Product compose (Linux/WSL with Docker)
cp deploy/enterprise-pilot/.env.example deploy/product/.env   # fill secrets
docker compose -f deploy/product/docker-compose.yml \
  -f deploy/product/docker-compose.spark-cutover.yml \
  -f deploy/enterprise-pilot/docker-compose.era-b.yml \
  up -d

# 4) Hermes: bash ops/ws-runtime-resync.sh
#    Client site long-running units: bash ops/ws-client-runtime-install.sh
#    (education-only pin enables shinrai-hermes@education only)
# 5) nginx/Caddy with TLS
```

**Product WS must not appear in env.** Plugin Runtime / Marketplace must not be started.
