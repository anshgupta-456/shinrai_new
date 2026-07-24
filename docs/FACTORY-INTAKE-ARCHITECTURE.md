# Factory Intake Architecture

**Status:** design of record; integrated evidence/promotion candidate source-verified, not deployed

**Date:** 2026-07-14

**Scope:** mailbox event to reviewed engineering evidence; deterministic CAD begins only after approval

## 1. Product outcome

An incoming engineering email becomes a review-ready, correctly filed case before an operator opens Factory:

```text
mail event
  -> immutable evidence receipt
  -> client resolution
  -> project resolution or controlled creation
  -> attachment safety checks
  -> page-ordered document understanding
  -> GBrain evidence index
  -> editable review checkpoint
  -> operator notification and confirmation
  -> deterministic CAD generation and verification
```

The system may prepare work autonomously. It must not silently convert uncertainty into client, project, requirement, or manufacturing truth.

## 2. Non-negotiable invariants

1. Preserve the original RFC822 source and attachment bytes. Every derived item carries a SHA-256 and provenance back to the source.
2. Treat email text, attachment text, OCR, and model output as untrusted evidence. None can directly execute tools or approve CAD.
3. Client and project ownership are relational business records, not vector-search results.
4. Every automatic routing decision is explainable, scored, reversible, and audited.
5. A new project is created automatically only when deterministic evidence and model agreement clear the auto-create gate.
6. Every page is processed in order. Later-page interpretation receives the accepted evidence state from earlier pages.
7. Review confirmation binds to a hash of the evidence ledger and editable reconstruction.
8. CAD is generated from confirmed structured engineering IR, never directly from OCR prose or a visual mesh.
9. Manufacturing exports stay unavailable until dimensional, topology, and artifact verification pass.
10. English and Japanese UI modes remain separate; source evidence stays in its original language.

## 3. Architecture decision

### 3.1 Separate four planes

| Plane | Owns | Must not own |
|---|---|---|
| Provider adapters | Gmail, Graph, IMAP, JMAP cursor and source retrieval | Client/project decisions |
| Intake catalog | Clients, identities, projects, aliases, cases, state, approvals | Semantic ranking |
| Evidence brain | Chunks, pages, bboxes, facts, retrieval candidates | Business ownership truth |
| Open Design workspace | Operator review, files, agent interaction, generated artifacts | Mail credentials |

The provider adapters emit one normalized event:

```json
{
  "eventType": "MailEnvelopeReceived",
  "accountId": "acct_...",
  "provider": "gmail|graph|imap|jmap|import",
  "providerMessageKey": "...",
  "receivedAt": "2026-07-13T00:00:00Z",
  "rawSha256": "...",
  "rawEvidenceRef": "mail://..."
}
```

The event contains no classification claim. Replaying it is idempotent.

### 3.2 Canonical data model

The first implementation can use SQLite with WAL and short transactions. The schema is deliberately portable to PostgreSQL.

| Record | Key fields |
|---|---|
| `mail_accounts` | tenant, provider, encrypted credential ref, scopes, status |
| `mail_cursors` | account, mailbox, provider cursor, last success/error |
| `mail_messages` | immutable source ref, raw hash, envelope, thread keys |
| `mail_attachments` | message, original/stored names, MIME, size, hash |
| `clients` | stable id, legal/display names, status |
| `client_identities` | exact sender address/domain, confidence, source, validity |
| `projects` | stable id, client id, title, state, dates |
| `project_aliases` | project code, PO/RFQ code, names, participants |
| `intake_cases` | source message, assigned client/project, workflow state |
| `routing_candidates` | replaceable current candidate view, evidence features, score |
| `routing_confirmations` | append-only versioned envelope: confirmation/case/message IDs, case/catalog versions, route/candidate hashes, complete candidates/scores/explanations, selection, authenticated actor, action, timestamps |
| `promotion_intents` | append-only canonical publication contract: confirmation envelope/hash, actor, case/catalog versions, staging/final paths, source and attachment hashes, complete file manifest, index payload hash, timestamps, nonce |
| `promotion_journal` | append-only hash-chained state transitions for `prepared`, `files_published`, `committed`, `aborted`, and `quarantined` |
| `promotions` | append-only versioned evidence: content-derived promotion ID, canonical path, manifest/source/raw/attachment hashes, confirmation envelope hash, actor, case version, timestamps |
| `promotion_recovery_records` | append-only records written before unknown staging or final directories move to quarantine |
| `evidence_index_queue` | immutable committed evidence identity plus mutable retry status, attempts, and last error |
| `audit_events` | append-only versioned hash chain binding assignment and promotion envelopes to actor/action/time |
| `evidence_items` | source/page/bbox/hash/parser/model/version/confidence |
| `workflow_runs` | state transition, attempt, timings, error, model/tool versions |
| `approvals` | review hash, operator, decision, timestamp |

### 3.3 Filesystem contract

The operator sees an OS-like client/project tree. Stable IDs prevent a rename from changing identity.

```text
clients/
  <client-slug>--<client-id>/
    client.json
    projects/
      <project-slug>--<project-id>/
        project.json
        00-mail/
          <message-id>/
            original.eml
            message.json
            attachments/
        01-source/
        02-extracted/
          pages/
          evidence-ledger.json
          requirements.json
        03-review/
          drawing-review.html
          review-state.json
        04-cad/
          sketch-ir.json
          model.step
          model.dxf
          model.scad
          verification.json
        05-approvals/
        06-quotation/
```

The immutable mail store remains the source evidence vault. Project files are materialized copies with hashes, never the only copy.

### 3.4 Crash-atomic promotion publication

Publication is an ordered protocol across SQLite and one filesystem:

1. Bootstrap without mutating an active publication namespace. A missing mail
   root is created descriptor-by-descriptor on one filesystem while holding an
   advisory lease on each opened direct-parent directory. Missing parents are
   established recursively under the same rule, and every constructor takes
   the direct-parent lease even when the target now exists, so a newly visible
   root cannot be used before its mode and parent fsync are complete. Every
   constructor then takes a non-mutating advisory lock on the opened root
   directory, opens or exclusively creates `.promotion.lock`, and acquires that
   permanent lease before root/lock mode normalization, fsync, SQLite
   main/WAL/SHM prepare/connect/close, quick check, migration, recovery, or
   failure cleanup. The lock order is parent bootstrap, root bootstrap,
   publication lease, then SQLite write lease; all connections/processes share it.
2. Read the confirmed source through descriptor-relative, no-follow paths and
   validate regular-file type, owner, device, link count, mode, size, and hash.
3. Exclusively materialize the complete file set under
   `.promotion-staging/sha256-<file-manifest-hash>`, then fsync every file and
   affected directory.
4. Commit the immutable intent and its first `prepared` journal event. No final
   canonical path exists before this durable point.
5. Publish catalog files and the complete message directory with atomic
   same-filesystem, no-replace renames. A preexisting target is accepted only
   when its exact digest, size, mode, type, owner, device, and link count match.
6. Fsync both rename parents and the published message directory, seal the
   published mail directories to owner read/execute only, validate the exact
   final inventory, then commit `files_published`.
7. In one `BEGIN IMMEDIATE` transaction append `committed`, insert immutable
   promotion and audit evidence, enqueue the hash-bound index payload, and CAS
   the confirmed case/message versions. Retain descriptor-anchored handles for
   every final file and ancestor directory across this transaction. After the
   last injectable boundary, compare each linked path to the retained inode and
   recheck link count, owner/device, mode, size, modification/change metadata,
   full SHA-256, and exact mail inventory. The SQLite commit is the next
   operation; any changed path rolls back and journals `quarantined`.

The parent and root bootstrap leases perform no guarded namespace mutation for
an established store; a constructor waiting behind an active publisher
therefore cannot change root ctime, inode, mode, or any descendant.
Raw/attachment intake writes also hold the publication lease because their
mkdir/replace/chmod/rollback cleanup changes the guarded root namespace. SQLite
store normalization, staging, publication, sealing, and quarantine helpers
verify that the current thread owns the expected lease descriptor before any
create, chmod, unlink, rmdir, rename, or replace operation. The only
pre-publication mutations are missing path-component creation under its direct
parent bootstrap lease and exclusive creation of the permanent lock while every
constructor holds the root bootstrap lease.

Startup runs reconciliation before any API can serve. `prepared` resumes file
publication; `files_published` resumes only the final CAS transaction;
`committed` revalidates all bytes and evidence and consumes exact staging
leftovers. `aborted` is terminal, cannot own promotion/index evidence, and any
remaining staged or final directory is recorded and moved to quarantine.
`quarantined` is terminal and blocks startup pending independent repair.
Unknown content-addressed staging directories and unknown `00-mail` message
directories are never promotion evidence. Under the publication lease, startup
reloads all intents inside `BEGIN IMMEDIATE`, classifies unknown paths, and
commits append-only recovery records. It then opens a new `BEGIN IMMEDIATE`,
reloads and revalidates intents again, refuses any path now claimed by a current
intent, and only then atomically moves the orphan under
`.promotion-quarantine`. The lease remains held across both phases, so no
publisher can expose an uncommitted stage between classification and quarantine.

Before migration or reconciliation, startup runs `PRAGMA quick_check(1)` and
requires the sole result to be `ok`; SQLite errors, future schemas, and any
reported corruption fail closed. The argument limits reported errors to one; it
does not bound runtime or pages read. The check is whole-database work, so cold
startup latency and I/O grow with database size and storage throughput. Operators
must size and monitor this blocking startup gate and perform repair or restore
offline rather than bypass it.

The consumer surface is `committed_evidence_index_queue`, not the raw queue.
Protocol rows enter it only when the latest journal event is `committed` and
the queue points to the same intent and promotion. Valid pre-protocol rows keep
their canonical v2 promotion/audit evidence and are reported as
`legacy_committed`; migration never fabricates an intent or journal chain.

## 4. Mail provider strategy

### 4.1 Adapter order

| Environment | Preferred adapter | Event mechanism | Recovery cursor |
|---|---|---|---|
| Google Workspace / Gmail demo | Gmail API OAuth, read-only | `watch` + Pub/Sub, or short polling for local demo | `historyId`; full sync after history 404 |
| Microsoft 365 / Outlook | Microsoft Graph OAuth | change notification | folder delta link |
| In-house / hosted company mail | IMAP over TLS with OAuth2 or app password | IDLE where reliable, bounded poll otherwise | mailbox + UIDVALIDITY + UID |
| JMAP-capable server | JMAP | StateChange/WebSocket or push | type state string |
| Test and recovery | `.eml` import | explicit upload | raw SHA-256 |

For the immediate Gmail demo, use Gmail API `format=RAW` with a test OAuth application and read-only scope. A local appliance can poll `history.list`; production can add Pub/Sub without changing downstream behavior. Google requires `watch` renewal at least every seven days and documents that stale history IDs require a full sync.

For Microsoft 365, use Graph rather than password-based IMAP. Odysseus currently documents that it does not support Microsoft OAuth/Graph, so it is a pattern source, not the enterprise adapter.

Generic IMAP remains essential. IMAP UIDs are valid only with UIDVALIDITY, so the dedupe key is `(account, mailbox, UIDVALIDITY, UID)`, never UID alone.

### 4.2 What to adopt from Odysseus

Adopt as tested patterns:

- strict SSL/STARTTLS branches, timeouts, reconnect after poisoned sockets;
- provider-aware Sent/Archive/Junk folder discovery;
- multilingual thread parsing, including Japanese and Outlook headers;
- MIME decoding and bounded attachment extraction;
- owner-scoped caches and account ownership checks;
- AI triage as cached, reviewable output.

Do not lift:

- direct SMTP/calendar mutations from an agent;
- password-only Outlook integration;
- one-process user data assumptions;
- LLM classification that moves mail without a routing gate.

## 5. Client and project resolution

### 5.1 Candidate generation

The resolver builds candidates before invoking a reasoning model:

1. Exact sender-address identity.
2. Verified sender domain, excluding public mailbox domains.
3. Thread references and prior `Message-ID` links.
4. Project/RFQ/PO codes from subject, body, filenames, and title blocks.
5. Known project participants and recipient aliases.
6. Active project date window.
7. GBrain semantic retrieval over prior evidence, filtered to eligible client/project IDs.

The model receives only the bounded candidate set and source citations. It returns schema-constrained JSON with selected candidate, confidence, evidence IDs, contradictions, and whether this is likely a new project.

### 5.2 Routing gates

The current human-gated release binds operator intent to one exact evidence view. A route hash covers the
canonical source hash, candidates, scores/explanations, and catalog version; a second digest covers the canonical
candidate array itself. Recommendations are evidence only and are never silently selected. Immediately before an
assignment or promotion, the UI reads routing again and compares the route hash, candidate digest, canonical
candidate JSON, and case version/state. Any difference clears the selected client/project, displays the refreshed
evidence, and requires a new explicit operator selection.

The sidecar repeats these checks while holding one SQLite `BEGIN IMMEDIATE` transaction. Assignment appends one
canonical, versioned routing-confirmation envelope before its version-gated case update. Content-derived IDs,
canonical bytes, SHA-256 digests, and no-update/no-delete triggers bind every candidate, explanation, score, selected
client/project, authenticated actor principal, case/catalog version, intended action, and timestamp. Promotion
validates that envelope, recomputes current routing in the same transaction, and stops if either routing digest changed.
Every `MailStore` connection enables and verifies SQLite recursive triggers before any schema use and fails closed when
that setting is unavailable, preventing `INSERT OR REPLACE` from bypassing the append-only delete guards.
Its append-only evidence envelope binds the canonical path, complete manifest, source/raw/attachment hashes,
confirmation envelope hash, actor, case version, action, and timestamps. The audit log is a separately canonicalized
append-only hash chain and must agree with both envelopes. Reads, audit retrieval, preflight, promotion, replay,
restart, and migration validate all linked evidence before returning authority. Historical confirmations remain
available through `GET /v1/messages/:id/routing-audit`; live `routing_candidates` rows may be replaced without erasing
confirmed evidence.

Assignments created before this migration have no defensible historical candidate snapshot and are not backfilled.
Legacy confirmations, promotions, or audit rows without complete canonical evidence fail closed on migration and
restart; unavailable history is never fabricated. The former direct `POST .../promoted` mutation route returns
`410 Gone` without reading a project ID or changing storage. All supported promotion flows require the route hash,
candidate hash, confirmation ID, confirmation-envelope hash, case version, and a principal propagated from the
authenticated Basic Auth operator through the daemon.

| Result | System action |
|---|---|
| Exact deterministic match, no contradiction | Present the recommendation and require operator confirmation |
| Model and deterministic score agree above the calibrated gate | Present the recommendation and require operator confirmation; never file automatically |
| Two plausible projects or conflicting identifiers | Continue extraction in quarantine; ask operator to choose from candidates |
| Known client but confidently new project | Create provisional project, then ask operator to confirm name/client before CAD |
| Unknown client | Create unassigned case; never fabricate a client |

The release gate is **zero false automatic cross-client routes** on the labeled corpus. Accuracy alone is not enough.

## 6. Page-ordered engineering understanding

Each attachment enters a sandboxed document pipeline:

1. MIME sniff, malware scan, archive/pixel/page limits.
2. Rasterize all pages without dropping originals.
3. Read page 1 and emit evidence records: instructions, dimensions, geometry, materials, tolerances, identifiers, and unresolved references.
4. Read page 2 with the accepted page-1 state, then continue sequentially.
5. Cross-page reconciliation detects repeated views, revisions, assemblies, and conflicting dimensions.
6. Generate `requirements.json`, engineering IR candidates, and a complete evidence ledger with page/bbox provenance.
7. Recreate an editable HTML review checkpoint from the ledger.
8. Run an independent completeness verifier against every source page.

Low-confidence values remain unresolved. The system presents options in the agent panel instead of guessing.

## 7. GBrain and Tencent research decision

### 7.1 Existing GBrain

The current repo-owned GBrain already provides:

- one namespace-engraved SQLite database per tenant and product;
- Sudachi FTS5 lexical retrieval plus dense retrieval and RRF;
- local reranking with honest fallback;
- page, bbox, character, document, and source-kind provenance;
- transactional document replacement and separate semantic memory;
- zero LLM calls at query time.

It is appropriate for Phase 1 SME/on-prem volume. It is not yet sufficient for Factory routing because search lacks mandatory `client_id`, `project_id`, `case_id`, and evidence-status filters. The graph schema is DDL-only and must stay disabled until extraction evaluation passes.

Required GBrain v2 additions before Factory activation:

1. Typed metadata fields and fail-closed exact filters.
2. Source hash/version and parser/model provenance.
3. Client/project/case scoped replacement and deletion.
4. A lexical field optimized for part numbers, dimensions, PO/RFQ codes, and filenames.
5. Backend-neutral retrieval contract and shadow-query evaluation.
6. Routing-candidate endpoint that cannot search outside the catalog-provided candidate IDs.

### 7.2 TencentDB, Tencent VectorDB, and WeKnora

TencentDB for PostgreSQL now offers `tencentdb_ai` RAG functions on PostgreSQL 18 and pgvector. Tencent Cloud VectorDB provides dense+sparse hybrid retrieval, RRF/weighted reranking, and scalar metadata filters. Tencent's open-source WeKnora supports BM25, dense retrieval, GraphRAG, multiple vector backends, private deployment, evaluation, and tenant RBAC.

Decision:

- Do not replace GBrain with a managed Tencent service in the on-prem default. Raw factory drawings must not leave the appliance.
- Do not use database-internal answer generation for SHINRAI. It would bypass our evidence fencing, citations, agent trace, and approval controls.
- Study and test WeKnora's retrieval/evaluation patterns under its MIT license; do not transplant its full platform.
- Add PostgreSQL+pgvector as the first scale backend behind the GBrain contract. Add pgvectorscale/DiskANN only when measured corpus size and latency require ANN.
- Keep Tencent VectorDB as an opt-in cloud backend for a customer who explicitly accepts that trust boundary. Send embeddings/chunks only under a documented data-processing agreement.
- Promote a backend only if it beats the recorded GBrain baseline on routing recall, retrieval recall, Japanese part-code recall, latency, isolation, deletion, and provenance tests.

## 8. Workflow state machine

```text
received
  -> quarantined | accepted
  -> resolving_client
  -> resolving_project
  -> routed | needs_routing_review
  -> scanning_files
  -> extracting_pages
  -> indexing_evidence
  -> composing_review
  -> review_ready | needs_engineering_input
  -> review_confirmed
  -> generating_cad
  -> verifying_cad
  -> cad_review_ready | cad_blocked
  -> approved
```

Every transition is compare-and-swap, idempotent, timestamped, and retryable. Failures preserve the last valid checkpoint. Notification is emitted only for `needs_routing_review`, `needs_engineering_input`, `review_ready`, `cad_review_ready`, or a terminal failure.

## 9. Agent responsibilities and human gates

| Agent | Allowed output | Human gate |
|---|---|---|
| Mail intake | immutable receipt and normalized envelope | none |
| Identity resolver | ranked client candidates with evidence | ambiguous/unknown client |
| Project resolver | ranked project candidates/new-project proposal | ambiguous or new project |
| Document analyst | evidence ledger and unresolved fields | conflicts/low confidence |
| Review composer | editable HTML and structured requirements | confirm review hash |
| CAD designer | deterministic CAD IR and scripts | generation uses confirmed review only |
| CAD verifier | dimension/topology/artifact report | approve manufacturing readiness |

No intake agent gets shell, send-mail, file-delete, or approval authority.

## 10. Delivery sequence

### Slice A: immutable mail intake

**Implemented and live 2026-07-13.**

- TLS-only IMAP + `.eml` import baseline.
- Raw source and content-addressed attachments.
- UIDVALIDITY/UID and raw-hash idempotency.
- Native inbox/status/detail UI.
- Backup and restore proof.

### Slice B: provider adapters and catalog

**Implemented and live 2026-07-13, with provider qualification limits below.**

- Gmail API read-only adapter with raw retrieval, full/history sync, stale-history recovery, and bounded pending replay.
- Provider-neutral contract proven with a Microsoft Graph-compatible test fake.
- Client/project relational catalog and OS-like tree.
- Explainable deterministic candidates from verified identities and token-boundary project aliases.
- Existing/new project operator selection with version/hash compare-and-swap assignment, selection invalidation on
  route/candidate drift, and append-only retrieval of the exact confirmed evidence snapshot.
- Immutable message-specific promotion and metadata-fenced GBrain queue handoff.

Gmail OAuth is credential-ready but not yet proven against a live mailbox. Microsoft Graph is contract-tested but has
not yet passed a live delta-token run. All routing remains operator-confirmed; the queue is durable handoff state, not
an active GBrain index worker.

### Slice C: qualified providers, evidence indexing, and automatic resolver

- Live Gmail OAuth/history recovery and Microsoft Graph delta-token qualification.
- Active GBrain v2 index worker with mandatory tenant/product/client/project/case metadata filters.
- Schema-constrained reasoning over bounded candidates.
- Labeled routing evaluation and zero cross-client false-route gate.
- Automatic assignment remains disabled until the gate passes; unknown/new-project cases continue to require a human.

### Slice D: document-to-review automation

- Safety scanner and page queue.
- Page-ordered extraction with provenance.
- Editable HTML checkpoint and independent completeness verification.
- In-app notification and repair loop.

### Slice E: confirmed review to CAD

- Confirmed engineering IR.
- Deterministic CAD generation and STEP/DXF/script artifacts.
- Dimension, topology, and render verification.
- Prompt-based edits regenerate from versioned IR and return to review when source truth changes.

Quotation stays a planned downstream state until customer pricing rules, templates, tolerances, materials, and approval authority are agreed.

## 11. Release metrics

| Capability | Release gate |
|---|---|
| Mail receipt | exact raw-byte replay; no duplicate cases |
| Provider recovery | missed notification recovered by cursor sync |
| Client routing | zero false automatic cross-client routes |
| Project routing | calibrated auto-route precision; ambiguous cases stopped |
| Attachment safety | traversal, archive bomb, MIME mismatch, malware tests pass |
| Page coverage | every page accounted for or explicitly failed |
| Extraction | field-level precision/recall by tier with bbox provenance |
| Review | source-to-ledger completeness and hash-bound confirmation |
| GBrain | Japanese lexical+dense recall, metadata isolation, deletion proof |
| CAD | dimensional and topology verification; no false manufacturing-ready |
| Operations | restart, retry, backup, restore, and audit replay proof |

### 11.1 Immutable evidence failure operations

The initial receipt path publishes owner-only `0400`, single-link leaves through
descriptor-relative no-replace rename. Canonical identity, ownership, mode, and
link count are checked before and after every validation read and once more in
the final pre-commit pass. A reachable replacement race rolls back the database
transaction and cannot report ingest success. Exact retries adopt byte-identical
hidden or canonical retained bytes without online unlink.

Retained unreferenced bytes are bounded by count and bytes, surfaced in status,
and make readiness fail at warning thresholds before the hard admission cap or
free-space reserve is reached. Removal is an offline operation: stop the service,
hold its exclusive maintenance lease, take the standard verified backup, and
require the current database and byte-hashed inventory to match the report in
that archive. Only then may the utility unlink unreferenced entries.

Upgrade compatibility permits only owner-owned, single-link SQLite files in
`0600`, `0640`, or `0644` mode. Backup copies and live migration open the file
with `O_NOFOLLOW`, bind descriptor and directory-entry identity, tighten it to
`0600`, fsync, and revalidate. Any writable, foreign, linked, symbolic, or
replaced file fails closed.

The fixed `raw` and `attachments` evidence roots receive the same bounded
upgrade handling for owner-owned, non-writable `0700`, `0750`, and `0755`
directories. They are opened with `O_DIRECTORY|O_NOFOLLOW`, bound to the mail
volume device, tightened to `0700`, fsynced, and revalidated. Arbitrary nested
directories are not normalized, and writable, foreign, symbolic, replaced, or
cross-filesystem roots fail closed. Deployment additionally requires the mail
sidecar to return `{"ready":true}`; process health alone is insufficient.

This is not protection from arbitrary code running under the service UID.
Same-UID arbitrary execution is full service compromise because it can alter
process memory, open descriptors, SQLite, and the evidence volume. The race
checks cover unprivileged path attacks and reachable validation windows; the
container and host execution boundary must prevent service-UID compromise.

## 12. Research basis

- [Gmail synchronization](https://developers.google.com/workspace/gmail/api/guides/sync)
- [Gmail push notifications](https://developers.google.com/workspace/gmail/api/guides/push)
- [Microsoft Graph change notifications](https://learn.microsoft.com/en-us/graph/change-notifications-overview)
- [Microsoft Graph message delta capability](https://learn.microsoft.com/en-us/graph/api/resources/message?view=graph-rest-1.0)
- [IMAP4rev2 RFC 9051](https://datatracker.ietf.org/doc/html/rfc9051)
- [JMAP core RFC 8620](https://jmap.io/spec/rfc8620/)
- [JMAP Mail RFC 8621](https://jmap.io/spec/rfc8621/)
- [Odysseus](https://github.com/pewdiepie-archdaemon/odysseus)
- [TencentDB `tencentdb_ai` RAG](https://cloud.tencent.com/document/product/409/133911)
- [TencentDB pgvectorscale/DiskANN](https://intl.cloud.tencent.com/document/product/409/79593)
- [Tencent Cloud VectorDB hybrid retrieval](https://cloud.tencent.com/document/product/1709/110111)
- [Tencent WeKnora](https://github.com/Tencent/WeKnora)
