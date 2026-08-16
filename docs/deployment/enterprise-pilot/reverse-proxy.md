---
title: Reverse Proxy — Enterprise Pilot
date: 2026-08-08
---

# Reverse Proxy Configuration

Artifacts:

- `deploy/enterprise-pilot/nginx/shinrai.conf`
- `deploy/enterprise-pilot/caddy/Caddyfile`
- Lab ingress reference: `deploy/product/cloudflared-config.yml` (FE + API only)

## Requirements

| Capability | Requirement |
|---|---|
| HTTPS | TLS 1.2+; HSTS optional behind corp edge |
| HTTP/1.1 | Required for SSE |
| WebSocket | Upgrade headers for future WS; SSE uses streaming HTTP |
| Buffering | **Off** for `/agent/*` SSE paths |
| Timeouts | `proxy_read_timeout` ≥ 600s for agent turns |
| Upstream | FE `:3137`, Core `:3001` only on public names |
| Internal | SIL / GBrain / OCR / Spark **not** on public vhosts |

## Public hostnames

| DNS | Upstream |
|---|---|
| `shinrai.<domain>` | `http://127.0.0.1:3137` (or `core-fe`) |
| `shinrai-api.<domain>` | `http://127.0.0.1:3001` (or `core-be`) |

Health (internal monitors only):

- `GET http://127.0.0.1:3001/health`
- `GET http://127.0.0.1:3137/` (or `/login`)
- `GET http://127.0.0.1:8210/health` (GBrain — not public)
- `GET http://127.0.0.1:8700/health` (SIL — not public)
- `GET http://127.0.0.1:9010/health` (OCR — not public)

## SSE / agent streaming

Core agent turns and Desktop Experience use SSE / chunked responses on `/agent/*`.

Nginx essentials:

```nginx
proxy_http_version 1.1;
proxy_set_header Connection "";
proxy_buffering off;
proxy_cache off;
proxy_read_timeout 600s;
```

Caddy: `flush_interval -1` on the API reverse_proxy.

## CORS

Core reflects `CORS_ORIGIN` allow-list only. Production:

```text
CORS_ORIGIN=https://shinrai.<domain>
```

Lab must list **both** `http://localhost:3137` and `http://127.0.0.1:3137` if FE uses either spelling while calling `127.0.0.1:3001`.

## Certificate renewal

- **certbot / ACME (Caddy automatic):** renew before expiry; reload RP.
- **corp MITM certs:** schedule rotation with Core/FE restart if pin used (prefer not pinning).
- After renew: `curl -I https://shinrai.<domain>/login` and API `/health` via public name.
