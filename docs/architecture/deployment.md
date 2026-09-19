---
title: Deployment Architecture
tags:
  - deployment
  - docker
  - appliance
  - topology
---

# Deployment Architecture

SHINRAI deploys as **two planes on one GPU box**: a CPU/product plane (Docker Compose,
`shinrai-net`) and a VRAM/model plane (the AI appliance, `llm-stack-net`). The same
shape repeats at client sites — see `docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md` for
the client-distribution contract.

## Topology

```mermaid
graph TB
    subgraph HOST["Workstation / appliance (WSL2 Ubuntu, RTX 6000 Ada 48GB)"]
        subgraph COMPOSE["deploy/product/docker-compose.yml · shinrai-net"]
            FE[core-fe :3137]
            BE[core-be :3001]
            GB[gbrain :8210]
            GBF[gbrain-factory :8212]
            UO[unlimited-ocr :9011→9010 · GPU]
            FR[factory-render :8421]
            FC[factory-compile :8422]
            FA[factory :8420]
            CFD[cloudflared]
        end
        subgraph LLM["deploy/llm-stack · llm-stack-net"]
            EMB[llm-embed :8220]
            RER[llm-rerank :8221]
            GEN[llm-genius :8003]
            FST[llm-fast :8004]
            GW[gateway :8090]
        end
        RT["hermes runtimes :8801-8805<br/>host processes (systemd at client sites)"]
    end
    CFD -->|shinrai.shristyverse.com| FE
    CFD -->|shinrai-api.shristyverse.com| BE
    BE -->|host.docker.internal| GEN & FST & RT
    GB & GBF --> EMB & RER
    FA --> FR & FC
```

## Service inventory (from `deploy/product/docker-compose.yml`)

| Service | Port (host) | Image/build | Volumes | Notes |
|---|---|---|---|---|
| `gbrain` | 127.0.0.1:8210 | `projects/shinrai/brain` | `gbrain-data:/data/gbrain` | healthcheck on `/health` |
| `gbrain-factory` | 127.0.0.1:8212→8210 | same image | `factory-gbrain-data` | separate brain for the Factory plane |
| `core-be` | 127.0.0.1:3001 | `deploy/product/Dockerfile.be` | `be-data:/data` | depends on both gbrains healthy |
| `unlimited-ocr` | 127.0.0.1:9011→9010 | `ingest/unlimited-ocr` | model dir `:ro` | `gpus: all`; SHINRAI-owned (not the shared :9010) |
| `factory-render` | 127.0.0.1:8421 | `factory/render` | `factory-render` | OpenSCAD + xvfb (GPL isolated) |
| `factory-compile` | 127.0.0.1:8422 | `factory/compile` | `factory-compile` | CadQuery/OCCT → STEP |
| `factory` | 127.0.0.1:8420 | `factory/api/Dockerfile` | `factory-jobs:/data/jobs` | the job API |
| `core-fe` | 127.0.0.1:3137 | `deploy/product/Dockerfile.fe` | — | Next.js standalone |
| `cloudflared` | — | `cloudflare/cloudflared` | tunnel config + creds `:ro` | ingress |

All ports bind **loopback only**; the tunnel (or a client's reverse proxy) is the only
ingress. `ingest` (:8209), `ocr-server` (:8829) and `asr` (:8211) ship in their own
compose files under their service directories, joined to `shinrai-net`.

## Fail-closed configuration

The compose file **refuses to parse** without the critical secrets:

```yaml
SUPABASE_JWT_SECRET: ${SUPABASE_JWT_SECRET:?set SUPABASE_JWT_SECRET in deploy/product/.env}
SHINRAI_MOAT_SECRET: ${SHINRAI_MOAT_SECRET:?set SHINRAI_MOAT_SECRET in deploy/product/.env}
SHINRAI_AGENT_RUNTIME_KEY_CORPORATE: ${RUNTIME_KEY_CORPORATE:?set RUNTIME_KEY_CORPORATE}
```

Fail-soft lanes are explicit: `SHINRAI_UNLIMITED_OCR_URL` unset/unreachable → the BE
falls back to deterministic LiteParse/ODL/PaddleOCR chunks — a down VLM never breaks
ingest.

## Product split (SKU pin)

Per `docs/ARCHITECTURE-PRODUCT-SPLIT.md`, single-SKU sites are a **Spark pack**
plus two env pins — not compose overlay YAMLs (do not add `compose.education.yml`):

- **BE:** `SHINRAI_ALLOWED_PRODUCTS` from pack `overlay.env` → Core `product.env` / `spark-cutover.env`. Unlicensed product → 403.
- **Hermes:** `ws-product-deploy.sh`, `ws-runtime-resync.sh`, `ws-runtime-bind-all-fix.sh`, and genius-verify mint/probe licensed homes only. Unset = workstation. Client sites: `ops/systemd/shinrai-hermes@.service` + `ops/ws-client-runtime-install.sh`.
- **Ingress:** `SHINRAI_PUBLIC_HOST` / `SHINRAI_API_PUBLIC_HOST` / `CLOUDFLARED_TUNNEL_ID` render the cloudflared config at deploy. Unset = workstation names.
- **FE:** `NEXT_PUBLIC_SHINRAI_PRODUCT` baked into `core-fe` at image build (`Dockerfile.fe` ARG). Hides login picker and profile switcher. Unset = workstation.

```bash
# After setting NEXT_PUBLIC_SHINRAI_PRODUCT in deploy/product/.env:
docker compose -f deploy/product/docker-compose.yml build core-fe
```

## Bring-up

```bash
cp deploy/product/.env.example deploy/product/.env   # fill secrets once
bash ops/ws-product-deploy.sh                        # ensures vision server, then compose up
```

`ops/ws-product-deploy.sh` also starts the per-product hermes runtimes (via
`agents/runtime/mk-home.sh` + `run-api-server.sh`) and runs the product smoke checks.
After a workstation reboot, `bash ops/ws-factory-vision-12b.sh` restores the factory
vision server (`:8005`).

## Ingress & DNS

`cloudflared` (config `deploy/product/cloudflared-config.yml`) maps
`shinrai.shristyverse.com` → FE and `shinrai-api.shristyverse.com` → BE. At client
sites the tunnel is optional — a client reverse proxy can front `:3137`/`:3001` instead.

## Survivability

- **Source of truth:** Forgejo on the workstation is the git remote of record;
  `git push origin main` mirrors to GitHub + Forgejo.
- **Backups:** dual restic repos on separate physical disks (E: + F:), daily timer +
  manual snapshot before destructive ops; monthly restore drill.
- **The workstation is a script:** `ops/ws-bootstrap.sh` respawns the machine
  (docker+GPU, Forgejo, restic, drives) if it dies.

## Related

- [Deployment → Docker](../deployment/docker.md) — commands and compose details
- [Deployment → GPU](../deployment/gpu.md) — VRAM budgets per model
- [Deployment → Production](../deployment/production.md) — runbook
- [Deployment → Configuration](../deployment/configuration.md) — the full env matrix
- [Overall System (C4)](overall-system.md)
