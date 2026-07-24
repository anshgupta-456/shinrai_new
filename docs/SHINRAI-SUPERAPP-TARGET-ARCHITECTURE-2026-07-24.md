# SHINRAI Superapp Target Architecture — 2026-07-24

> Producer: SHRISTYVERSE G.K. (JAPAN) / スリスティバース合同会社
> Status: proposed design of record for the next implementation slices.
> Evidence baseline:
> `docs/SHINRAI-SUPERAPP-SYSTEM-AUDIT-2026-07-24.md`.

## Decision

Build a **modular monolith at the user boundary and isolated modules at every
authority/data boundary**.

- One origin, one account, one browser session, one global shell.
- One local AI gateway and one model alias contract.
- One primary identity database per deployment.
- Separate Corporate, Education, and Factory domain databases.
- Separate product GBrain, approvals, connector credentials, audit, networks,
  and export manifests.
- Common capabilities are shared packages, not globally shared data.
- The same edition package runs in `umbrella` or `standalone` mode.

This is a control-plane unification. It is not a data-plane merge.

## Target topology

```mermaid
flowchart TB
    U["Browser / PWA / desktop shell<br/>rendering, local UI state, previews"] --> E["Shinrai Edge / BFF<br/>one origin · secure cookies · CSRF · locale"]
    E --> I["Identity Control Plane<br/>users · credentials · memberships · sessions · devices"]
    E --> S["Shinrai Design Shell<br/>launcher · product switcher · search · account · status"]

    S --> C["Corporate Edition"]
    S --> D["Education Edition"]
    S --> F["Factory Edition"]

    C --> CP["Corporate capability packs"]
    D --> EP["Education capability packs"]
    F --> FP["Factory capability packs"]

    CP --> CDB[("Corporate DBs<br/>workspace · mail · calendar · meeting · approvals")]
    EP --> EDB[("Education DBs<br/>workspace · assessment · approvals")]
    FP --> FDB[("Factory DBs<br/>workspace · intake · evidence · CAD · approvals")]

    C --> CG[("Corporate GBrain")]
    D --> EG[("Education GBrain")]
    F --> FG[("Factory GBrain")]

    C --> Q["AI Gateway<br/>admission · fairness · budgets · telemetry"]
    D --> Q
    F --> Q
    Q --> L["shinrai-genius serving backend"]
    Q --> B["BGE embed / rerank"]
    Q --> A["CPU ASR / deterministic ingest"]
```

## Deployment modes

### Umbrella mode

```text
SHINRAI_DEPLOYMENT_MODE=umbrella

/login             -> platform identity only
/launcher          -> memberships for all admitted products
/corporate/*       -> Corporate product assertion
/education/*       -> Education product assertion
/factory/*         -> Factory product assertion
/factory/login     -> /login?next=/factory
```

The Factory local operator login is not registered on the umbrella public edge.
Fresh password confirmation for CAD still uses the primary identity authority
and mints the existing short-lived, one-use Factory reauthentication assertion.

### Standalone mode

```text
SHINRAI_DEPLOYMENT_MODE=standalone
SHINRAI_PRODUCT=factory|corporate|education

/login             -> package-local identity control plane
/<product>/*       -> the one packaged edition
```

Standalone uses the same identity schema and service image, seeded with only the
packaged product. It has no runtime dependency on the umbrella platform.

## Identity and session architecture

### Authority contract

The primary identity database is the only store that may contain:

- login credentials;
- account status and global revocation version;
- organization/tenant memberships;
- browser session families;
- trusted-device state;
- reauthentication challenges;
- platform device codes;
- identity audit events.

Product databases contain domain data and, where required, a non-secret subject
projection. They do not contain password hashes or browser refresh tokens.

### Target SQLite schema

```sql
CREATE TABLE schema_migrations (
  version INTEGER PRIMARY KEY,
  applied_at INTEGER NOT NULL,
  release_sha TEXT NOT NULL
);

CREATE TABLE tenants (
  id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('active', 'suspended'))
);

CREATE TABLE users (
  id TEXT PRIMARY KEY,
  email_normalized TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('active', 'disabled')),
  auth_version INTEGER NOT NULL DEFAULT 1,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE TABLE credentials (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  kind TEXT NOT NULL CHECK (kind IN ('password', 'webauthn')),
  secret_hash TEXT,
  public_key_cbor BLOB,
  algorithm TEXT NOT NULL,
  parameters_json TEXT NOT NULL,
  sign_count INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  rotated_at INTEGER NOT NULL,
  CHECK (
    (kind = 'password' AND secret_hash IS NOT NULL AND public_key_cbor IS NULL)
    OR
    (kind = 'webauthn' AND secret_hash IS NULL AND public_key_cbor IS NOT NULL)
  )
);

CREATE UNIQUE INDEX one_password_per_user
  ON credentials(user_id) WHERE kind = 'password';

CREATE TABLE products (
  id TEXT PRIMARY KEY CHECK (id IN ('corporate', 'education', 'factory')),
  enabled INTEGER NOT NULL
);

CREATE TABLE memberships (
  user_id TEXT NOT NULL REFERENCES users(id),
  tenant_id TEXT NOT NULL REFERENCES tenants(id),
  product_id TEXT NOT NULL REFERENCES products(id),
  role TEXT NOT NULL,
  entitlement_version INTEGER NOT NULL DEFAULT 1,
  enabled INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (user_id, tenant_id, product_id)
);

CREATE TABLE session_families (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  refresh_hash TEXT NOT NULL UNIQUE,
  auth_version INTEGER NOT NULL,
  device_id TEXT,
  issued_at INTEGER NOT NULL,
  idle_expires_at INTEGER NOT NULL,
  absolute_expires_at INTEGER NOT NULL,
  revoked_at INTEGER
);

CREATE TABLE reauth_challenges (
  jti TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  tenant_id TEXT NOT NULL REFERENCES tenants(id),
  product_id TEXT NOT NULL REFERENCES products(id),
  purpose TEXT NOT NULL,
  evidence_hash TEXT,
  expires_at INTEGER NOT NULL,
  consumed_at INTEGER
);

CREATE TABLE device_codes (
  code_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  tenant_id TEXT NOT NULL REFERENCES tenants(id),
  product_id TEXT NOT NULL REFERENCES products(id),
  purpose TEXT NOT NULL,
  auth_version INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  consumed_at INTEGER,
  revoked_at INTEGER
);

CREATE TABLE identity_audit (
  id INTEGER PRIMARY KEY,
  occurred_at INTEGER NOT NULL,
  actor_id TEXT,
  event_type TEXT NOT NULL,
  subject_hash TEXT NOT NULL,
  result TEXT NOT NULL,
  previous_event_hash TEXT,
  event_hash TEXT NOT NULL UNIQUE
);
```

Production requirements:

- WAL, foreign keys, bounded busy timeout, short write transactions;
- one bounded writer queue for identity mutations;
- Argon2id when the audited runtime dependency is available, otherwise the
  current scrypt contract with versioned parameters;
- constant-time credential verification and a dummy hash path;
- `HttpOnly`, `Secure`, `SameSite` cookies;
- CSRF protection on state-changing browser routes;
- no credential, assertion, or refresh token in JavaScript storage;
- WebAuthn/passkeys as an additive local credential, never a cloud dependency;
- optional LDAP/OIDC federation through a local adapter for client sites.

### Browser and product tokens

```text
browser:
  __Host-shinrai_session
    opaque session-family handle
    short idle renewal, bounded absolute lifetime

edge -> product:
  Ed25519 product assertion
    sub, tenant, product, role, auth_version, entitlement_version
    <= 5 minute TTL
    never accepted for a sibling product

Factory CAD reauth:
  Ed25519 single-use assertion
    sub, tenant, product=factory, purpose=cad-approval
    request_hash, evidence_hash, jti, <= 2 minute TTL
```

The edge/BFF injects the product assertion after validating the browser session.
Ordinary frontend JavaScript never reads or forwards it manually.

## Identity migration

### State transformation

```text
current:
  gateway identity DB
  + Corporate password DB
  + Education password DB
  + Factory password DB
  + Factory standalone principals

target umbrella:
  primary identity DB
  + no product password DBs
  + Factory domain approval DB (no login password)

target standalone package:
  package-local primary identity DB
  + product domain DBs
```

### Migration sequence

1. **Freeze and prove**
   - bind exact root/platform/edition/model SHAs;
   - take crash-consistent backup of all identity and product volumes;
   - run a fresh scratch restore;
   - export counts and logical identity hashes, never credential material.
2. **Create shadow identity**
   - create the new schema in a new named volume;
   - import operators/users, tenants, memberships, roles, device-code revocation,
     and audit metadata;
   - do not copy the gateway's intentionally unusable password hash.
3. **Migrate credential**
   - for the current protected demonstration operator, seed the central
     credential from the bounded operator password file without exposing it;
   - for future multi-user migrations, either verify the presented password
     against every required legacy product hash and immediately rehash once, or
     require a controlled password reset;
   - increment `auth_version` and revoke all legacy platform/product sessions.
4. **Shadow-verify**
   - central login;
   - launcher memberships;
   - product assertion non-replay;
   - cross-product denial;
   - Factory fresh reauthentication and one-use CAD approval;
   - rotation and disabled-user revocation.
5. **Cut over edge**
   - platform login becomes the only umbrella login;
   - `/factory/login` redirects to platform login in umbrella mode;
   - product password databases mount read-only and are no longer consulted.
6. **Soak**
   - run full route/theme/auth/agent/journey acceptance;
   - run 24-hour exact-release soak;
   - prove backup and restore of the new identity boundary.
7. **Retire**
   - use the existing founder-signed retirement authority;
   - archive and remove product auth volumes only after exact inventory and
     rollback evidence are accepted;
   - retain Factory standalone identity code and package tests.

There is no safe “dual write passwords everywhere” phase. It recreates the
current drift problem.

## Domain database architecture

| Boundary | Umbrella persistence | Standalone persistence |
| --- | --- | --- |
| Identity | one `identity.db` | one package-local `identity.db` |
| Corporate | workspace, communications, meeting, approvals, memory, blobs | same files |
| Education | workspace, assessment, approvals, memory, blobs | same files |
| Factory | workspace, mail/catalog, evidence, CAD approvals, blobs | same files |
| Knowledge | one GBrain file per tenant × product | same files |
| Audit | identity audit + product-local effect audit | same split |

Common utilities follow a **shared-code, isolated-state** rule:

- Files, Knowledge, Memory, Approvals are admitted to all products.
- Mail, Calendar, Meeting are reusable packages but admitted to Corporate by
  default.
- Education communication remains disabled unless a customer edition manifest
  explicitly admits it.
- Factory mail intake remains an engineering intake service, not the user's
  Corporate mailbox.

Each package declares:

- source digest;
- database migrations;
- product admission;
- network classes;
- credential classes;
- read tools;
- approval actions;
- external effects;
- backup roots;
- health checks;
- acceptance journeys.

## Unified UI/UX

### One shell

Every authenticated route uses the same frame:

```text
┌────────────────────────────────────────────────────────────┐
│ Shinrai | Product switcher | Search / command | Status | Me│
├───────────────┬────────────────────────────────────────────┤
│ Product nav   │ Product workspace                          │
│               │                                            │
│ Recent work   │ Contextual assistant / task mode           │
│ Approvals     │ Sources · progress · approval consequences  │
└───────────────┴────────────────────────────────────────────┘
```

Global shell ownership:

- product launcher/switcher;
- account, locale, theme, session, and trusted-device settings;
- appliance status;
- cross-product recent-item shell with no cross-product content preview;
- command/search entry that fans out only after per-product authorization;
- notification counts containing no sensitive sibling-product payload.

Edition ownership:

- sidebar modules;
- domain workspace;
- domain-specific assistant task modes;
- product sources and memory;
- product approvals and audit;
- product-specific accent token, never an unrelated design language.

### ChatGPT-like modes without a monolith

The assistant composer selects a deterministic task contract:

- `General` — bounded product orchestrator;
- `Research` — source-grounded, local knowledge and approved web policy;
- `Meeting` — Corporate transcript/minutes;
- `Grade` / `Exam` — Education assessment;
- `Drawing Review` / `CAD` — Factory evidence and reauthentication.

The mode selects skills and capability packs. It does not weaken product or
approval boundaries.

### Umbrella/standalone visual contract

The same design tokens and components render both modes:

- `ShinraiShell`;
- `ProductSwitcher`;
- `GlobalSearch`;
- `ApplianceStatus`;
- `AssistantComposer`;
- `WorkTrace`;
- `SourceCitation`;
- `ApprovalCard`;
- `LocaleControl`;
- `AccountMenu`.

Standalone hides the product switcher; it does not substitute an unrelated
login or shell.

## 20-user capacity contract

### Define the claim

The minimum supported appliance claim is:

```text
20 authenticated, concurrently active users
20 simultaneous deterministic/read requests
20 queued short generation requests without failure
N simultaneous running generations determined by the admitted profile
```

It is not:

```text
20 simultaneous 256K-context, unlimited-reasoning generations on one 48 GB GPU
```

### Initial SLOs

| Workload | Target |
| --- | --- |
| login/session/product switch | p95 < 300 ms on LAN |
| normal product read/search | p95 < 500 ms excluding connector latency |
| deterministic GBrain retrieval | p95 < 1.5 s |
| model admission response | p95 < 100 ms |
| queued interactive generation | first queue update < 250 ms |
| short interactive generation | p95 complete < 10 s for the qualified probe |
| queue wait | visible, cancellable, bounded; no silent proxy timeout |
| deep/vision workflow | explicit long-running job with progress and resume |
| approval inspect/reject/execute | available when model is busy |

The final token/latency thresholds must be bound to named corpus cases and
hardware profiles.

### Gateway scheduler

```pseudo
admit(request):
  authenticate service identity
  validate product and tenant scope
  classify deterministic | interactive | deep | background
  estimate prompt_tokens + output_budget + reviewer_fanout
  reject if request exceeds profile limits
  reject or defer if user/product queue quota is exceeded
  enqueue with weighted fair key (tenant, product, user)
  reserve capacity for interactive primary turns
  stream queue position and cancellation handle

dispatch():
  while serving slot is available:
    choose next request by weighted fair queue
    avoid dispatching all slots to one workflow's reviewers
    execute with deadline and token budget
    publish TTFT, throughput, finish reason, and release identity
    release reservation even on disconnect or tool failure
```

Required routes:

```text
GET  /health
GET  /v1/models
POST /v1/chat/completions
POST /v1/embeddings
POST /v1/rerank
GET  /shinrai/capacity
GET  /shinrai/metrics
POST /shinrai/requests/:id/cancel
POST /shinrai/admin/drain
```

`/shinrai/capacity` reports profile, backend, active/deferred requests, slot
count, token budgets, memory headroom, and an honest admission reason.

### Serving evaluation matrix

Do not change production from the current two-slot release until a sealed
benchmark compares:

| Backend/profile | Candidate |
| --- | --- |
| llama.cpp deep baseline | 2 × 256K |
| llama.cpp balanced | 4 × 128K |
| llama.cpp interactive | 8 × 64K |
| vLLM | paged KV, continuous batching, prefix cache, supported quantized KV |
| TensorRT-LLM | paged attention and in-flight batching on fixed NVIDIA profile |

Each candidate must run:

- 1, 2, 4, 8, and 20 request concurrency;
- short chat, JA business writing, tools, structured JSON;
- RAG at 4K/16K/64K/128K/256K where supported;
- multimodal document/drawing cases;
- reviewer fanout;
- cancellation and client disconnect;
- Corporate/Education/Factory fairness;
- long Factory request while Corporate/Education remain interactive;
- memory high-water mark, OOM recovery, and post-failure health.

Promotion requires no regression in JA/EN quality, citations, tool arguments,
approval non-mutation, Factory evidence safety, or product isolation.

### Current WS versus DGX Spark

The current WS is x86-64 with an Ada `sm_89` runtime and 48 GB discrete VRAM.
DGX Spark is ARM64 Grace Blackwell with 128 GB unified memory and a different
container/runtime target. Therefore:

- weights may be reusable when the backend supports them;
- current serving binaries and container images are not reusable as-is;
- build and attest multi-architecture images;
- reserve unified memory for OS, product containers, database cache, ingest,
  and model allocator headroom;
- benchmark latency rather than assuming larger unified memory is faster;
- refuse boot when predicted residency plus KV and headroom exceed the profile.

## Client/server work split

### Client CPU/RAM

- React rendering, routing, local view state, keyboard interaction;
- virtualized tables, documents, and PDF page views;
- thumbnails, image resize for preview, waveform rendering;
- upload chunking, resumable transfer, and pre-upload SHA-256;
- draft editing, optimistic UI, offline-safe non-authoritative drafts;
- local accessibility and locale formatting.

### Product server CPU/RAM

- identity, sessions, policy, CSRF, entitlements;
- SQLite domain writes, audit, backup, connectors;
- deterministic parsing, file validation, malware/content guards;
- GBrain FTS and result assembly;
- CPU ASR where accepted;
- queueing, admission, SSE, cancellation, and orchestration.

### GPU / unified-memory appliance

- Genius prompt processing and generation;
- image/document understanding after deterministic extraction;
- embeddings and reranking;
- explicitly admitted OCR/vision models only after release evaluation.

The browser never receives model keys, approval secrets, connector credentials,
or authoritative domain state.

## Implementation blueprint

### Slice 0 — stabilize and make evidence repeatable

1. Add restart policy and reboot-reconciliation tests for every active service.
2. Protect exact current/candidate/two rollback images.
3. Perform bounded Docker cache reclamation and prove post-cleanup health.
4. Replace the stale load verifier with:
   - status-aware curl/fetch;
   - candidate product health;
   - 20-request model queue probe;
   - authenticated product journeys;
   - p50/p95/max, queue peak, and content assertions.
5. Add a generated, non-secret runtime inventory artifact.

Expected outcome: a reboot and a repeat audit return the exact accepted release.

### Slice 1 — multi-user identity core

1. Implement versioned schema and repository interface.
2. Support multiple users, tenants, memberships, and roles.
3. Add session families, revocation, device records, and audit chain.
4. Keep existing Ed25519 product assertion and Factory reauth contracts.
5. Add mutation tests for disabled users, stale auth versions, membership
   removal, cross-product replay, session theft/reuse, and one-use reauth.

Expected outcome: 20 test users can log in independently without credential
sharing or cross-product access.

### Slice 2 — umbrella cutover

1. Seed shadow identity from protected migration input.
2. Switch portal login/session to the new store.
3. Remove product auth DBs from umbrella mounts.
4. Route `/factory/login` through platform identity in umbrella mode.
5. Retain standalone Factory login in its package Compose/Caddy contract.
6. Run public EN/JA route, auth, agent, approval, and journey acceptance.

Expected outcome: one public login and one switcher for all admitted products.

### Slice 3 — shared shell and capability SDK

1. Promote design tokens/components into a versioned shell package.
2. Make edition manifests the sole nav/mode/capability source.
3. Extract common packs without merging their data.
4. Repoint `products/*` ownership entries after legacy retirement.
5. Add visual regression at desktop/tablet/mobile and EN/JA.

Expected outcome: every edition feels like one product while remaining separately
buildable.

### Slice 4 — AI gateway and capacity

1. Implement service-authenticated gateway and capacity route.
2. Add fair queues, workflow cost, budgets, cancellation, and metrics.
3. Route product proxies, GBrain embed, and rerank through the gateway.
4. Benchmark and admit one discrete-GPU profile.
5. Build ARM64/Blackwell images and admit one DGX Spark profile separately.

Expected outcome: 20 active users receive bounded, observable service without one
long product workflow monopolizing the appliance.

### Slice 5 — packaging and expo release

1. Produce signed manifests for umbrella, Corporate, Education, and Factory.
2. Include SBOM, model provenance, license notices, backup/restore, capacity
   report, and health report.
3. Run clean-machine install and restore drills.
4. Run exact-release soak.
5. Record live browser evidence for launcher, product switch, representative
   journey, approval consequence, and local-appliance degradation.

Expected outcome: one expo superapp and three client-ready standalone packages
from the same source and release graph.

## Verification gates

### Identity

- 20 distinct users;
- role and membership mutation tests;
- login rate limits and constant failure copy;
- session rotation/revocation;
- cross-product replay denied;
- Factory CAD reauth single-use;
- no password hashes outside the primary identity DB.

### Data

- separate product DB files and volumes;
- separate GBrain namespace files;
- no sibling product network path;
- online SQLite backup and integrity check;
- fresh-scratch restore;
- export one product without sibling data.

### Capacity

- 20-request bounded probe;
- real workload matrix and p95;
- queue fairness and cancellation;
- OOM/timeout/disconnect recovery;
- model identity and signed runtime attestation;
- reboot recovery.

### UX

- one umbrella login;
- one product switcher;
- consistent global shell;
- no local Factory login in umbrella mode;
- standalone package hides sibling products;
- EN/JA and responsive visual regression;
- no raw model/runtime/vendor branding;
- appliance busy/degraded/offline states.

### Release

- exact repository and submodule pins;
- immutable image/model digests;
- SBOM and licenses;
- backup/restore receipt;
- public route/auth/agent/journey proofs;
- exact-release soak;
- founder-signed retirement authority for any deletion.

## Expo demonstration path

1. Sign in once.
2. Open Corporate, summarize a meeting, draft an email, and show the approval
   consequence without sending.
3. Switch to Education without re-entering credentials, grade an evidence-linked
   submission, and show the separate approval ledger.
4. Switch to Factory, reconstruct a drawing, review evidence, reauthenticate,
   create constrained CAD, and show manufacturing export remains blocked.
5. Open appliance status and show all inference is local.
6. Disconnect external network while preserving local product operation.
7. Show the standalone Factory package using the same shell and contracts with
   no Corporate/Education data or runtime dependency.
