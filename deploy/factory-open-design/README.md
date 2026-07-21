# SHINRAI Factory deployment

This adapter deploys the Open Design engine pinned at
`4567a0d57557b29eb79ef1f7a40826f2b801d982`. The submodule remains clean and
replaceable. During the image build, the numbered zero-context patches under
`patches/` are applied to an ephemeral archive of that exact commit. The
deployment fails if the commit or any patched line drifts.

Open Design is not the product or public brand. It is an unmodified, pinned
Apache-2.0 vendor engine used behind the SHINRAI edition adapter. The complete,
independently deployable product is **SHINRAI Factory**. Corporate and Education
continue to run from `deploy/product`; no Factory route, credential, database,
RAG namespace, model process, corpus, mail plane, signer, or CAD service exists
inside that shared stack.

The edition layer provides the SHINRAI Factory identity and a focused
manufacturing-design workspace while preserving the Open Design project,
artifact, preview, file, and agent engines. It exposes only English and
Japanese, removes community, marketplace, social, media, and unrelated design
entry points, disables upstream analytics and cloud onboarding, and keeps four
bounded workflows: drawing review, design workspace, parametric 3D CAD, and
engineering review. `/mail`,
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

The Factory Home workspace can also prepare a drawing directly from the
client's configured read-only corpus. `FACTORY_CORPUS_HOST_ROOT` is mounted only
into the Factory application as `/factory-corpus:ro`. Discovery is
operator-authenticated and bounded to 512 regular PDFs, four directory levels,
and 20 MiB per file; symlinks, path escapes, non-PDF content, and files that
change during import are rejected. Imported bytes and SHA-256 provenance enter
the same prepared-project and genius review workflow as Gmail attachments.
An explicit CAD follow-up in that project is routed to the
`shinrai-parametric-cad` skill before prompt composition, even when the project
started as a drawing review. The daemon requires a newly validated
`.factory/cad-request.json`, auto-continues one incomplete CAD turn, and then
fails closed rather than unlocking approval without the request.

The isolated Factory credential authority now provides the Issue #22 approval
boundary. Plain chat confirmation is insufficient. In standalone mode the
operator re-enters the Factory-local password. Under the explicit
`platform-sso` Compose profile, a stateless public-key-only edge verifies the
launcher assertion and forwards the two HttpOnly platform/product cookies plus
the password-only request to the same-origin platform identity endpoint for
fresh re-authentication; it never receives the identity signing key. Both
paths mint a Factory-local approval bound to the project, CAD-request hash, and
review-evidence hash. The verifier atomically consumes that approval once
before the deterministic executor can create draft STEP/STL artifacts.
Manufacturing export remains disabled.

On the canonical umbrella route, `/factory/approvals` is intercepted before
the vendor workspace and served by the authenticated platform edge. The page
contains only a schema-validated, redacted signer audit plus the dedicated
fresh-reauth instruction. It has no action forms or scripts; API confirmation
and execution attempts fail with `fresh_reauthentication_required`.

The runtime image builds the pinned Grok Build source and exposes its ACP
server as the sole coding/agent runtime. Direct requests for any other agent
identifier fail closed. The image replaces the upstream skill catalogue with
the four reviewed skills under `skills/` and removes bundled marketplace
plugins, generic design systems, media prompt templates, craft packs, and
community pets. Grok sessions and generated projects remain in the isolated
`/app/.od` volume.

## Deploy

1. Use a dedicated client host with ports 80/443 available, DNS for
   `FACTORY_PUBLIC_HOSTNAME` pointing at it, Docker with GPU support, and the
   Factory model files staged under `FACTORY_MODEL_ROOT`.
2. Initialize the submodule with `git submodule update --init --depth 1 projects/Factory`.
3. Create the private environment file from `.env.example`. Set
   `FACTORY_PUBLIC_HOSTNAME`, `FACTORY_AUTH_ORIGIN`, and
   `OPEN_DESIGN_ALLOWED_ORIGINS` to the same client HTTPS hostname. Set
   `FACTORY_CORPUS_HOST_ROOT` to the client's readable, non-symlink drawing
   corpus directory; it is mounted read-only and is never shared with the other
   SHINRAI products.
4. Create `FACTORY_AUTH_SECRETS_DIR` as UID 1001, mode 0700; create its
   `operator-password`, `session-signing-key`, `cad-approval-signing-key`, and
   `platform-cad-bridge-token` files as UID 1001, mode 0600. The bridge token
   is used only by the optional platform edge and signer; it is not an identity
   or CAD signing key.
   Generate `OD_API_TOKEN`, `FACTORY_MAIL_INTERNAL_TOKEN`, and
   `FACTORY_INDEXER_TOKEN`, `FACTORY_CAD_VERIFY_TOKEN`, and
   `FACTORY_CAD_EXECUTOR_TOKEN` independently.
   Create `FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE` only at
   `/var/lib/shinrai/secrets/factory/cad-artifact-hmac-key` as exactly 32
   random binary bytes, root:root mode 0400 with one hard link. Each managed
   ancestor from `/var/lib/shinrai` through `secrets/factory` must be a
   non-symlink root:root mode-0700 directory. It must not live on drvfs, in
   `FACTORY_AUTH_SECRETS_DIR` or reuse/derive either CAD token. Only that exact
   file is mounted into the design daemon; the root entrypoint opens it on FD
   3 and permanently drops to UID/GID 1001 before application startup. The
   daemon consumes and closes the descriptor before an agent child can start.
   Provision it once with
   `bash ops/ws-factory-cad-artifact-key.sh provision`; the command uses
   exclusive creation and never rotates or overwrites an existing key.
5. Run `bash ops/ws-factory-open-design-deploy.sh`. Standalone deployments use
   the default local-operator services. The umbrella deployment additionally
   enables the `platform-sso` profile, supplies the platform Ed25519 public key,
   sets `FACTORY_PLATFORM_ORIGIN` to the canonical umbrella HTTPS origin, and
   joins only `factory-platform-edge` to the identity network. This origin is
   deliberately independent from the standalone `FACTORY_AUTH_ORIGIN`.

The deploy command applies the reviewed edition patches in order, runs the mail evidence contract tests, and takes verified snapshots before and after a redeploy. The
daily campus backup runs the installed `factory-open-design-backup.sh` hook.
It briefly freezes every writer, copies without mutating the live volume,
preserves each service UID, and captures the signed CAD store with its exact
root-only HMAC authority, Factory environment, and four Factory auth secrets
in one root-custodied immutable generation. An atomic `LATEST` pointer is
published only after a fresh extraction has passed the complete restore proof. The backup and
`factory-open-design-restore-drill.sh` authenticate every stored CAD generation
and its STEP/STL/preview bytes, validate every SQLite database, and prove the
restored data trees remain writable by their declared service UIDs. Generations
are staged at `/var/lib/shinrai-backups/factory-open-design/generations/` for both encrypted
restic repositories; authority bytes or a standalone authority digest are
never written to logs or runtime attestation.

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

Both commands run under root custody, stop the mail container, and require the
service-lifetime offline lease. `reconcile` first creates and restore-tests the
normal verified backup. It projects only the authenticated orphan inventory
into a short-lived UID/GID 1001 recovery lease; the archive's HMAC authority,
environment, and auth secrets never enter the mail container. Reconciliation then requires the
live database fingerprint and every orphan path, size, and SHA-256 to match its
archived inventory. It removes only unreferenced entries. Any mismatch fails
closed and requires a new backup before retry.

The package includes its own TLS Caddy edge, listening on 80/443 under the
client's `FACTORY_PUBLIC_HOSTNAME`. Behind it, the private `/factory/login`
route talks only to the Factory-local auth gateway. The package has one Factory
operator credential, a Factory signing key, an auth SQLite volume, and an
`HttpOnly; Secure; SameSite=Strict; Path=/factory` local session cookie. The
canonical umbrella route instead accepts only the launcher's
`__Host-shinrai_factory` cookie and verifies its exact short-lived Factory
claims. Neither a Corporate/Education assertion, a client product header, nor
an unsigned token can authenticate Factory. Private files are mounted read-only
from a UID-1001, mode-0600 host directory and are not placed in the repository.
Factory has no public Basic Auth and no published daemon host port. Persistent
state follows the upstream `projects/Factory/AGENTS.md` daemon data contract.

The runtime enforces one OpenAI-compatible product-local bridge and one model
alias: `shinrai-genius`. Operators do not configure a provider or API key. The
read-only managed Grok Build configuration disables telemetry, feedback,
automatic updates, public web tools, remote MCP injection, and public model
catalogues; startup replaces any mutable copy before the agent can run. Its
262,144-token context contract matches each of the two slots carved from the
524,288-token local Gemma 4 server context. Standalone serving pins the
official normal sampling defaults (`temperature=1.0`, `top_p=0.95`,
`top_k=64`); the signed model-runtime contract binds those settings into
artifact digest `sha256:51ff5654bb2f6c152fbf9155d16a4e489c2639809c48b7f0d6372d474133013b`.

Every Factory release is minted only from a clean workspace. The deploy derives
one canonical, immutable runtime attestation from the exact root commit, the
ordered `0001`-`0021` patch names and content digests, the pinned Grok Build
source revision, and the exact `shinrai-genius` artifact digest. The document is
stored read-only at `/usr/share/shinrai-factory/runtime-attestation.json` and
duplicated as OCI image labels. The unified candidate resolves the running
Factory container to its immutable image ID and requires the container document,
container labels, and image labels to equal the current root before it creates a
Factory bridge. Candidate deployment never rebuilds or recreates Factory.

The application container is attached only to the internal
`factory-open-design-net`, so it has no direct internet access. The complete
package includes `factory-llm`, `factory-embed`, `factory-rerank`, and
`factory-gbrain` on a second private `factory-ai-net`; `factory-llm-proxy` is
the sole fixed route to the Factory model. Factory volumes, model paths,
embeddings, reranker, GBrain namespace, and model processes are all distinct
from the other products. The daemon SSRF allowlist contains only the bridge
hostname.

`factory-mail-intake` is the only service attached to the separate egress
network because it must reach a configured mail server. It has no public port,
no Open Design API token, and no model access. IMAP targets must be explicit
allowlisted FQDNs; localhost, IP literals, wildcard hostnames, and arbitrary
mail-host injection fail before a socket opens. The design daemon reaches it
only through the internal network using a dedicated token.

After a human-confirmed promotion, the Factory-only evidence indexer claims
the immutable queue record, indexes the email body into Factory GBrain, and
marks the same record complete or retryable. Its retrieval metadata requires
exact `client_id`, `project_id`, and `case_id` matches; no client/project/case
scope can retrieve a differently fenced record. Attachment page extraction is
still a separate, explicitly labeled future slice and is never fabricated.

## Product boundary

Factory provides editable engineering review plus a bounded parametric CAD
draft lane. The Factory genius may create only an evidence-linked
`.factory/cad-request.json`; a separate browser-authenticated signer binds the
exact request and evidence hashes, and an isolated CadQuery executor emits STEP
and STL. The result is always labeled `draft_non_manufacturing`; final-CAD,
manufacturing-ready, quote-ready, and release claims remain blocked. Immutable EML/IMAP receipt, the
read-only Gmail API history adapter, provider-neutral Graph test contract,
relational client/project catalog, human-confirmed filing, canonical OS-like
project tree, and metadata-fenced evidence-index queue are implemented. The
reasoning resolver, automatic attachment page processing, expanded feature
kernels, engineering release verification, and quotation rules remain separate milestones.

## Hosting boundary

The Factory application requires persistent daemon state, private source
uploads, Factory-local login, the isolated local-model bridge, and workstation
backups. Each client deployment is authoritative for that client: set
`FACTORY_AUTH_ORIGIN` and `OPEN_DESIGN_ALLOWED_ORIGINS` to that client's HTTPS
Factory origin and provision the package's own model and secret directories.
Hosted verification records are not product instances and must never become a
duplicate customer-data plane.
