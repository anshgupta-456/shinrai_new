# Factory Phase 1 deployment

This adapter deploys the Open Design engine pinned at
`4567a0d57557b29eb79ef1f7a40826f2b801d982`. The submodule remains clean and
replaceable. During the image build, the numbered zero-context patches under
`patches/` are applied to an ephemeral archive of that exact commit. The
deployment fails if the commit or any patched line drifts.

Open Design remains a standalone product. Corporate and Education continue to
run from `deploy/product`; no Factory route, data plane, or CAD service remains
inside that shared stack.

The edition layer provides the SHINRAI Factory identity and a focused
manufacturing-design workspace while preserving the Open Design project,
artifact, preview, file, and agent engines. It exposes only English and
Japanese, removes community, marketplace, social, media, and unrelated design
entry points, disables upstream analytics and cloud onboarding, and keeps three
workflows: drawing review, design workspace, and engineering review. `/mail`,
`/workflows`, and `/connections` are Factory-native pages; unsupported
upstream routes normalize to the Factory workspace.

The `/mail` workspace is backed by a separate intake service. It preserves raw
RFC822 messages byte-for-byte, stores attachments under content-addressed
names, deduplicates IMAP delivery by mailbox + UIDVALIDITY + UID, records
oversized rejects, and never renders source HTML. TLS-only IMAP is optional;
without credentials the same evidence path can be tested through `.eml`
import. Deterministic evidence ranks catalog candidates, but every assignment and
new-project decision is still confirmed by an operator. Recommendations never select a
project automatically. Each selection is bound to the exact route hash and canonical
candidate snapshot the operator reviewed; changed evidence clears the selection and
blocks assignment and promotion until the operator chooses again. Confirmed candidates,
scores, explanations, and selected IDs are retained in an append-only, hash-validated
routing audit even after later catalog refreshes. The design of record is
[`docs/FACTORY-INTAKE-ARCHITECTURE.md`](../../docs/FACTORY-INTAKE-ARCHITECTURE.md).

Promotion publication uses a crash-reconciled SQLite/filesystem protocol. All
bytes are first written with exclusive creation into a read-only,
content-addressed staging directory on the mail volume; descriptor-based reads
reject symlinks, special files, hardlinks, unsafe modes, path escapes, owner
changes, and filesystem changes. Files and every affected directory are
fsynced. A missing data root is created descriptor-by-descriptor while holding
an advisory lease on each opened direct-parent directory; every constructor
participates in that same parent lease, so none can observe a newly created
root before its mode and parent fsync are complete. Every constructor then takes
a non-mutating advisory lock on the opened root directory before it opens or exclusively creates
`.promotion.lock`, and acquires the permanent publication lease before any
root/lock normalization, SQLite prepare/connect/check/migrate/reconcile, or
failure cleanup. Every startup, recovery, intake evidence writer, and publisher
holds that same permanent lease before a guarded filesystem mutation or SQLite
write lease. Internal namespace mutation helpers verify lease ownership by
descriptor and thread before touching disk. A
canonical, append-only `prepared` intent and journal event are committed before
any final path is published. Catalog files and the complete message directory
move with same-filesystem no-replace renames, exact existing bytes are safely
adopted, and the published mail tree is sealed owner-read/execute-only. A
`files_published` event is committed before one CAS transaction appends
`committed`, promotion evidence, audit evidence, and the index job while
advancing the case and message. Finalization retains descriptor-anchored
directory and file handles across the transaction and rechecks path/inode/link,
mode, size, timestamps, complete hashes, and exact mail inventory after the last
fault boundary; the SQLite commit is the next operation.

Every service start validates the SQLite file and sidecars, runs
`PRAGMA quick_check(1)` before migration or recovery writes, replays all
incomplete intents before serving, and revalidates committed bytes and canonical
evidence. Orphan classification first reloads intents inside `BEGIN IMMEDIATE`
under the publication lease and commits an append-only recovery record. Before
the quarantine rename, it starts another `BEGIN IMMEDIATE`, reloads and
revalidates current intents, and refuses to move a newly claimed path. Corruption,
impossible/future journal state, mismatched final bytes, or a quarantined intent
blocks startup. `quick_check(1)` bounds returned errors, not work: it scans the
database, so startup latency and I/O scale with database size and volume
throughput. Index consumers use `committed_evidence_index_queue`; queue evidence
identity is immutable while retry status, attempt count, and errors remain
mutable. Schema migration keeps valid pre-protocol promotions explicitly
`legacy_committed` and does not create fictional intents or journal events.

Drawing review accepts PDF, PNG, JPEG, and WebP sources. Trusted helpers stage
all source pages in deterministic numerical order; the local multimodal agent
reads each page, writes a provenance ledger, and renders one editable review
artifact through the immutable template. The template follows the active
English or Japanese UI language and provides browser-local revise, reject, and
reset controls only. Those controls do not persist or imply human authorization.
Every output remains editable and explicitly non-manufacturing.

Downstream concept activation and human-decision persistence are disabled.
Issue #22 must provide an isolated human-approval signer before either can be
reintroduced; the agent process, project filesystem, chat text, and UI contain
no authorization path in this baseline.

The runtime image then adds OpenCode `1.17.18` for local design-agent runs and
replaces the upstream skill catalogue with the three reviewed skills under
`skills/`. The runtime also removes bundled marketplace plugins, generic design
systems, media prompt templates, craft packs, and community pets. OpenCode
state and generated projects remain in the isolated `/app/.od` volume.

## Deploy

1. Initialize the submodule with `git submodule update --init --depth 1 projects/Factory`.
2. Create the private environment file from `.env.example`.
3. Run `bash ops/ws-factory-open-design-deploy.sh`.

The deploy command applies the reviewed edition patches in order, runs the mail evidence contract tests, and takes verified snapshots before and after a redeploy. The
daily campus backup runs the installed `factory-open-design-backup.sh` hook,
which briefly pauses the design service, stops the mail service, archives both data volumes,
validates both extracted SQLite databases, and stages the archive under
`/home/dev/.shinrai/db-snapshots/` for both restic repositories.

### Immutable evidence orphan operations

Initial evidence publication is append-only while the service is online. A
crash can retain a hidden prepublication leaf or an unreferenced canonical leaf.
Exact retries adopt byte-identical retained bytes; the online path never removes
unreferenced evidence.

`GET /v1/status` exposes the bounded orphan inventory and configured limits.
`GET /ready` returns `503 orphan_pressure` at warning thresholds or for an
unsafe or incomplete inventory, before another write reaches the hard cap.
`/health` remains a liveness probe.

Run maintenance only through the workstation wrapper:

```bash
bash ops/ws-factory-mail-orphans.sh inspect
bash ops/ws-factory-mail-orphans.sh reconcile
```

Both commands stop the mail container and require the service-lifetime offline
lease. `reconcile` first creates the normal verified backup, then requires the
live database fingerprint and every orphan path, size, and SHA-256 to match its
archived inventory. It removes only unreferenced entries. Any mismatch fails
closed and requires a new backup before retry.

The public edge terminates at Caddy under
`https://shinrai.shristyverse.com/factory`. The Core frontend uses the current
password-auth operator session to issue an HttpOnly Factory-path cookie, and
the Caddy forward-auth gateway validates that session against Core on every
request before it injects the daemon token. Factory has no public Basic Auth,
no separately configured password, and no published daemon host port. Persistent state follows the upstream
`projects/Factory/AGENTS.md` daemon data directory contract.

The runtime enforces one OpenAI-compatible provider and one model:
`shinrai/qwen35-9b-vision`. Operators do not need to configure a provider or API
key. Inline OpenCode configuration disables sharing and update checks, rejects
web tools, and allowlists only the local SHINRAI provider.

The application container is attached only to the internal
`factory-open-design-net`, so it has no direct internet or model-network
access. `factory-llm-proxy` is the sole bridge to `llm-stack-net`; its fixed
route forwards only to `llm-genius:8080`, publishes no host port, and cannot be
used as a general forward proxy. The daemon SSRF allowlist contains only the
bridge hostname.

`factory-mail-intake` is the only service attached to the separate egress
network because it must reach a configured mail server. It has no public port,
no Open Design API token, no model access, and no access to `shinrai-net` or
`llm-stack-net`. The design daemon reaches it only through the internal network
using a dedicated token.

## Product boundary

Phase 1 is an editable engineering review workspace. Its HTML artifacts are
source-page review aids, not deterministic CAD. The Factory skills explicitly
block downstream concepts, meshes, STEP, DXF, final-CAD, manufacturing-ready,
quote-ready, and authorization claims until issue #22 and later backend slices
provide independently verifiable boundaries. Sequential local page review is
implemented; human authorization is not. Immutable EML/IMAP receipt, the
read-only Gmail API history adapter, provider-neutral Graph test contract,
relational client/project catalog, human-confirmed filing, canonical OS-like
project tree, and metadata-fenced evidence-index queue are implemented. The
reasoning resolver, GBrain v2 index worker, automatic page processing,
deterministic CAD kernels, and quotation rules remain separate milestones.

## Hosting boundary

The Factory application requires persistent daemon state, private source
uploads, Basic Auth, the isolated local-model bridge, and workstation backups,
so `factory.shristyverse.com` remains the authoritative on-prem deployment.
Sites hosts only the owner-only
[Slice B verification record](https://shinrai-factory-slice-b-20260713.leafy-olive-1627.chatgpt.site),
not a duplicate product or customer-data plane. Its verified access policy has
one allowed user and zero groups.
