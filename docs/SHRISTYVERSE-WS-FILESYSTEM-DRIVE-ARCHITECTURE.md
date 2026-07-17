# Shristyverse WS Filesystem and Drive Architecture

**Status:** Design of record, 2026-07-17
**Machine:** `SHRISTYVERSE` / `shristyverse-win`
**Scope:** Every Shristyverse project, including all Shinrai products and
capability packs

## Goals

1. One canonical Git checkout per repository on the WS.
2. Linux filesystem semantics for Git, SQLite, Docker state, and live services.
3. Explicit hot, bulk, operational, and disaster-recovery drive roles.
4. Product-local isolation within Shinrai.
5. Reconstructible releases identified by source commits and OCI digests.
6. Capacity thresholds and retention policy instead of emergency pruning.

The machine-readable drive contract is `deploy/workstation/layout.v1.json`.
The authoritative project inventory is `deploy/workstation/projects.v1.json`.
`ops/ws-storage-audit.sh` verifies both, and `ops/ws-project-storage.sh`
provisions a registered project's non-source roots.

## Canonical roots

```text
/home/dev/projects/                         ext4 source checkouts
  shinrai-ws/                              only canonical Shinrai superproject
  <other-project>/                         one checkout per Shristyverse project

/srv/shristyverse/releases/                ext4 immutable release manifests
  <project>/<release-id>/

/var/lib/shristyverse/                     ext4 live application state
  shinrai/
    identity/
    corporate/
    education/
    factory/

/mnt/d/                                    hot NVMe assets and caches
  models/                                  active verified model artifacts
  builds/shristyverse/<project>/           disposable build cache
  cache/shristyverse/<project>/            disposable download cache
  secrets/                                 protected host custody; never prompts

/mnt/e/shristyverse/projects/              bulk/cold project bytes
  <project>/shared/{datasets,corpora,artifacts,exports,archive}/
  <project>/products/<product>/{datasets,corpora,artifacts,exports,archive}/
/mnt/e/shristyverse/backup-repo/           primary physical-disk DR repository

/mnt/f/shristyverse/projects/              operational project bytes
  <project>/shared/{logs,checkpoints,staging}/
  <project>/products/<product>/{logs,checkpoints,staging}/
/mnt/f/restic-snapshots-v2/                 secondary physical-disk DR repository
```

`/home/dev` is inside the ext4 WSL virtual disk that physically lives on D:.
It therefore combines NVMe placement with correct Linux locking, permissions,
case sensitivity, Git behavior, and SQLite semantics. `/mnt/d/projects` is not
the source root and should remain empty. Direct 9p-mounted Git worktrees are
retired.

Every source checkout must appear exactly once in the registry. Storage
provisioning rejects unknown project slugs; onboarding a new project therefore
starts with an explicit registry review rather than silently creating new
top-level directories.

## Drive policy

| Drive | Role | Allowed | Prohibited |
|---|---|---|---|
| C | Windows system | Windows and WSL host components only | Shristyverse project writes |
| D | Hot immutable assets/cache | Active models, build/download caches, protected host secrets, WSL VHDX | Git worktrees, live SQLite, Docker volume bind data |
| E | Bulk/cold/primary DR | Datasets, corpora, artifacts, exports, append-only archives, primary restic repo | Live databases and latency-sensitive queues |
| F | Operational/secondary DR | Logs, checkpoints, staging, restore scratch, secondary restic repo | Sole copy of source, data, or release evidence |

E and F are Windows-backed DrvFs mounts. When WSL metadata is disabled, Linux
`chmod` is not an enforcement boundary there. The host folders require Windows
ACLs, and containers receive only their exact project/product subdirectory.
Live databases and secrets remain on protected ext4 or existing host-custody
paths with their native access controls.

## Shinrai product isolation

Corporate, Education, and Factory may share physical hardware and the stateless
Gemma serving plane. They do not share:

- application databases;
- blobs;
- GBrain indexes;
- Memory Fabric ledgers;
- Shinrai Build session homes;
- connector credentials;
- product assertions or approval keys;
- approval executors;
- Docker networks.

Every live volume is labeled with project, product, environment, data class,
backup class, and retention class. Customer bundles apply the same layout under
their own on-prem root.

The E and F roots also have `products/<product>` partitions for Identity,
Corporate, Education, and Factory. The `shared` directory is restricted to
explicitly cross-product, non-tenant material; product files and derived data
never enter it.

## Source and release flow

1. The Mac edits only `/Users/shivashish/Desktop/SHINRAI-WS` and its pinned
   submodules.
2. Candidate commits are pushed to GitHub and Forgejo.
3. `/home/dev/projects/shinrai-ws` fetches the exact graph; it never receives a
   tar replacement of source.
4. The WS builds signed OCI images and a release evidence manifest.
5. Candidate services run from immutable image digests and product bundle
   locks.
6. Real client devices test `https://shinrai.shristyverse.com`.
7. After acceptance and soak, `current` advances atomically to the accepted
   release manifest. Data volumes are never stored inside a source checkout.

## Capacity and retention

- Linux/ext4 warning: 85%; critical: 90%.
- Docker build cache is disposable only after the retained release set is
  known. Never use an unscoped prune.
- Retain current production, current candidate, and the last two accepted
  rollback image sets. Images referenced by their manifests are protected.
- Build caches older than the release window may be removed by a bounded
  maintenance job after backup and health checks.
- Active models on D are content-addressed and contract-pinned. Old models move
  to E archive only after no release manifest references them.
- Datasets belong on E. D may hold only a bounded active cache or symlink.
- Logs rotate on F and must not be the only audit record; durable bounded audit
  state remains in backed-up product storage.

## Current migration ledger

1. **Complete 2026-07-17:** keep `/home/dev/projects/shinrai-ws` as the sole
   canonical Shinrai checkout.
2. **Complete 2026-07-17:** three stale Factory worktrees were proven clean and
   unmounted, preserved as verified bundles under
   `/mnt/e/shristyverse/projects/shinrai/shared/archive/ws-checkouts-20260717`,
   and retired with Git-managed worktree removal.
3. **Complete 2026-07-17:** provision `/mnt/e/shristyverse/projects` and
   `/mnt/f/shristyverse/projects` for registered `shinrai` and
   registered projects using the idempotent tool. The fresh-start registry
   initially contains only `shinrai`.
4. Classify the current 277 GB under `/mnt/d/datasets`; move bulk datasets to E
   by manifest and checksum, never by blind deletion.
5. Inventory Docker's 658 GB of images and 585 GB of build cache. Protect all
   image digests referenced by current/candidate/rollback manifests before a
   bounded cache cleanup.
6. Update backup selection to include source refs, release manifests, live
   product snapshots, E project metadata, and F operational manifests.
7. Run a restore drill before any live state migration.

No live database, Docker volume, model, dataset, or release image moves merely
because the target architecture exists. Each migration requires an inventory,
checksum, backup, bounded cutover, and public health verification.
