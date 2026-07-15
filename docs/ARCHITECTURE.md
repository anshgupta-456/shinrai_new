# SHRISTYVERSE ARCHITECTURE — Mac ↔ Workstation contract + filesystem doctrine
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · written 2026-06-10 (the rebuild)

## Machines
- **Mac (M5/24GB)** — thin dev terminal: edit, typecheck, unit tests, git. NO models, NO stack.
  Workspace: `~/Desktop/SHINRAI-WS/` (founder-chosen). ⚠ macOS TCC: after a reboot grant Terminal Full Disk Access if Desktop reads EPERM.
- **Workstation `shristyverse-win`** (RTX 6000 Ada 48GB / 128GB / ~26TB) — runs EVERYTHING:
  Docker in WSL2 (`Ubuntu-24.04`, user `dev`), all models, the live product, Forgejo, backups.
  SSH: `ssh shristyverse-win` (BatchMode works). Tailscale 100.92.25.101 — VERIFY before use (verify-state rule).

## WS drive doctrine (which drive, what for, why) — MULTI-PROJECT by design
The drives serve the whole company, not one product: every future project gets
`/mnt/d/projects/<name>` (hot checkout) + `/mnt/e/ai/datasets/<name>` (bulk data) +
a Forgejo repo + automatic membership in the campus backup set. Nothing is Shinrai-hardcoded.
| Drive | Size | Role | Contents | Rules |
|---|---|---|---|---|
| **C:** | 3.7T | Windows | OS only | never touch |
| **D:** | 3.7T NVMe | **HOT / working** | `/mnt/d/WSL` (distro vhdx) · `/mnt/d/docker-data` · `/mnt/d/models/{gemma4-qat,retrieval}` (ACTIVE serving models only) · `/mnt/d/projects/` (active checkouts pulled from Forgejo) · `/mnt/d/secrets/` · `/mnt/d/docs/` · **Forgejo data** | fast path only; anything >few-hundred-MB that isn't actively served goes to E: |
| **E:** | 15T HDD | **BULK / cold** | `/mnt/e/ai/{datasets,corpora,models-archive,eval,scratch}` (dataset home; reseed staging `/mnt/e/ai/datasets/shinrai`) · `/mnt/e/archive/<date>/` (retired things MOVE here — never deleted) · `/mnt/e/shristyverse/backup-repo` (**restic DR repo — separate physical disk from D:**) | datasets land here FIRST; archives are append-only |
| **F:** | 3.7T | **snapshots / scratch** | `/mnt/f/restic-snapshots` (second restic repo) · `/mnt/f/restic-cache` · logs · scratch | the second copy of every backup |

## Source-of-truth + sync (the 2026-06-10 lesson, never again)
1. **Forgejo on the WS is the git remote of record** (`http://localhost:3000`, ops user `shristyverse-ops`,
   creds in `/home/dev/.git-credentials`). Data on D:, backed up nightly to BOTH restic repos.
2. **Mac = a clone. WS deploy checkout = a clone.** `git push` moves code; the old tar-rsync "full sync"
   (rm -rf + extract) is RETIRED for source (kept only for bulk binary assets).
3. Every green step commits AND pushes. A repo that exists in one directory is one `rm -rf` from extinction.

## Backups (3-2-1, automated)
- restic **campus job**: `/mnt/d/projects` + docs + ops + Forgejo data + configs + verified Core/Factory snapshots
  → repo on **E:** AND repo on **F:** (two disks), daily systemd timer + manual `campus-backup.sh` before any risky op.
- Passwords: WS `/home/dev/.config/restic/password` + Mac `~/Backups/shristyverse-restic.password`
  + the founder's password manager. A backup with a lost password is not a backup (two locked repos taught us).
- Monthly RESTORE DRILL: restore one snapshot to scratch, diff spot-check. An untested backup is a hypothesis.

## Agent blast-radius rules (binding on every AI session, every tool)
- NO `rm -rf`, `docker volume prune/rm`, `docker image prune -a`, or recursive deletes on project/data paths
  outside the approved `ops/` cleanup scripts.
- Any destructive/cleanup op: (1) fresh restic snapshot FIRST, (2) MOVE to `/mnt/e/archive/<date>/` instead of delete,
  (3) verify the live domain returns 200 + `docker ps` healthy AFTER.
- Concurrent sessions: check `docker events` / recent file mtimes before assuming exclusive ownership.

## Runtime topology (current WS split, 2026-06-30)

SHINRAI now runs as two planes, matching the client-site future:

- **AI appliance / VRAM plane:** one OpenAI-compatible gateway on `:8090/v1`
  owns model routing, inference backends, MCP-facing tools, and capacity policy.
  The live WS gateway exposes aliases such as `shinrai-genius`,
  `shinrai-genius`; raw serving port `:8003` is an implementation detail behind
  the gateway. Fast policy runtimes share this model endpoint.
- **Model utility services:** embedding and rerank remain on `llm-stack-net`
  (`llm-embed`, `llm-rerank`) until the gateway exposes stable
  `/v1/embeddings` and `/v1/rerank` routes for all appliance profiles.
- **CPU/product plane:** `core-fe` :3137, `core-be` :3001, `gbrain` :8210,
  `ingest` :8209, `asr` :8211, hermes runtimes :8801-:8804, sync/connectors,
  approvals, audit, and SQLite state. Core BE is intentionally not attached to
  `llm-stack-net`; it reaches the AI appliance via `host.docker.internal:8090`.
  GBrain remains attached to both `shinrai-net` and `llm-stack-net` while
  embed/rerank are still direct model-plane services.
- **Ingress:** cloudflared tunnel → `shinrai.shristyverse.com` (FE) and
  `shinrai-api.shristyverse.com` (BE).

The user-facing product and future edge clients must never receive raw model
ports, model keys, or model weights. They talk to Core; Core talks to the local
AI gateway by service identity and model alias.

## Client-site distribution topology

The product distribution target is now documented in
`docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`: user computers run only the
SHINRAI client shell, while a local AI appliance serves model APIs from discrete
VRAM or NVIDIA/AMD unified memory. Core BE remains the moat, tenancy, memory,
RAG, audit, and model-routing boundary. Browsers never receive raw model API
keys or model weights.
