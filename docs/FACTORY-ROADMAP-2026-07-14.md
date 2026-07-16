# Factory Release Roadmap - 2026-07-16

> **2026-07-16 Grok-only source candidate — verified locally, not deployed.**
> The accepted Factory source and thin edition package now build source-pinned
> Grok Build as the sole coding/agent runtime. The former fallback executable,
> environment/configuration, model catalogue, UI selection, and direct API
> admission are removed. The patch stack rejects every non-Grok agent ID and
> preserves the native Factory workspace, skills, provenance, product-local
> model bridge, unified-login overlay, and CAD signer. The live evidence below
> remains proof of the preceding deployed candidate until this delta passes a
> separate WS deployment and browser gate.

> **2026-07-16 deployed independent Factory candidate — verified, synced, not
> merged to `main`.** `codex/factory-project-workflow-hardening` at
> `93e0fdd17d19f3c95c3a3f9e25652be1751d2819` is the active Factory release
> candidate on the Mac workspace, WS checkout, GitHub branch, and Forgejo
> branch. Factory is deployed as a complete package: its own login/session
> authority, signer, mail service, corpus mount, GBrain, embedding/reranking,
> evidence indexer, private `shinrai-genius` model path, and CadQuery executor.
> Corporate and Education are not in its data, RAG, LLM, credential, or Docker
> network path.

> **2026-07-16 human workflow verification — passed.** In the in-app browser,
> a Factory corpus drawing was reviewed page by page, the Factory genius created
> the evidence-bound request for a 779 × 147 × 3 mm SUS 2B plate, and a local
> operator password re-confirmation generated the deterministic CadQuery 2.8.0
> artifact. The persisted Gmail-document project was also opened and its
> independently generated CAD verification record was checked. Both records are
> honestly `draft_non_manufacturing`; manufacturing export remains blocked.

> **2026-07-16 preceding startup hardening — passed.** The deployed predecessor
> bundled `ripgrep` and disabled its fallback's remote model fetch. The current
> source candidate retains bundled `/usr/bin/rg` and removes the fallback
> executable and configuration entirely.

## 2026-07-16 Release Tasks

| Task | Verified outcome |
| --- | --- |
| Complete isolated Factory deployment | WS `93e0fdd1`, all Factory services healthy; Factory remains the standalone `/factory` product. |
| Corpus → genius → CAD | Browser proof: evidence-only SUS 2B 779 × 147 × 3 mm request, password-bound approval, CadQuery 2.8.0 output, `draft_non_manufacturing`. |
| Gmail document → CAD | Browser proof: persisted Gmail project has a 590 × 257 × 2.3 mm CadQuery 2.8.0 verification record and blocked manufacturing export. |
| Eliminate agent startup egress stalls | `ripgrep` is image-bundled and remote models fetch is disabled; private Factory model proxy is retained. |
| Source gates | Factory Node deployment contracts 32/32; complete Factory Python deployment gate passed before the WS image swap. |
| Synchronization | Mac, WS, GitHub, and Forgejo all reference `93e0fdd1` on this candidate branch. |

Remaining work is deliberate product scope, not a release blocker: manufacturing
export stays blocked pending future manufacturing validation, and quotation
rules remain a separate governed product slice. The older status entries below
are historical and superseded where they conflict with this release record.

> **2026-07-16 bounded genius-CAD candidate — completed by the release record
> above.** Factory now includes a fourth `Parametric 3D CAD` genius skill.
> The agent may author only an evidence-linked `.factory/cad-request.json` for
> the bounded `sketch_extrude_v1` schema; it cannot execute geometry code or
> write CAD files. A Factory-local password re-confirmation signer binds the
> operator, project, exact request hash, and complete evidence-bundle hash in
> an immutable audit record. A separate non-root CadQuery 2.8.0 executor then
> emits STEP and STL on Factory's internal network. Outputs remain
> `draft_non_manufacturing` and manufacturing export remains blocked. Local
> proof covers the signer boundary, exact vendor-patch reconstruction, browser
> approval flow, and native B-rep export. The dedicated client-host deployment
> with Factory's own genius model is still the release gate; no shared
> Corporate/Education database, RAG, model, auth, network, or secret is used.

> **2026-07-15 package-independence correction — historical; deployed on
> 2026-07-16.** Factory now owns its login authority, session database and
> signing key, LLM/embed/rerank/GBrain services, model mounts, GBrain volume,
> and evidence-index worker. The old Core session bridge and shared model
> network are retired from `deploy/factory-open-design`. Promoted email bodies
> are indexed with immutable client/project/case metadata and retrieval requires
> all requested metadata fences. The new stack is deliberately blocked from
> being co-started on the current single-GPU host while the other product model
> stack runs; it must be installed as the complete Factory package on its own
> client host or scheduled cutover. All older Core-auth/shared-model claims
> below are historical.

## 2026-07-15 Candidate Update

The active candidate is `codex/factory-project-workflow-hardening` at
`d8e888bf8de353c257864b3427e54621cc2f345f` before this cleanup commit. It is
deployed and synchronized across Mac, workstation, GitHub, and Forgejo, but is
not merged to `main`.

Completed on the candidate:

- Factory remains mounted and authenticated under `/factory`; the Core rewrite
  handoff no longer leaks its short-lived token into upstream access logs.
- OvisOCR2 `0.9B` is the local structured document parser on `:9011`; a real
  seven-page Japanese Factory PDF parsed successfully.
- Qwopus `:8004` and Qwen vision `:8009` are stopped. Their launchers and model
  switch modes are now retired; fast policy runtimes share `shinrai-genius`.
- The canonical product ownership map now gives Corporate, Education, and
  Factory the same four facets: FE, BE, AI, and Infra/Docs.
- ShinraiDB, Shinrai Models, and ShinraiCode are defined as SHINRAI-owned
  contracts with explicit vendor provenance at the adapter/license boundary.

Still open:

- Automatic Ovis extraction of a newly received Factory attachment and
  metadata-fenced publication into GBrain.
- GBrain v2 exact client/project/case filters and an idempotent index worker.
- Editable page-ordered evidence review feeding confirmed engineering IR.
- Deterministic 2D/3D CAD generation, validation, and download.
- The full Factory Python suite has a concurrent SQLite bootstrap test that
  passed in isolation after two failures in the broad run; this flake must be
  eliminated before treating the database bootstrap gate as deterministic.

Graphify produced a local AST audit of the SHINRAI-owned code subset: 786 code
files, 19,673 nodes, and 47,878 edges. It remains an engineering analysis
artifact, not a production Factory dependency.

## Release Position

Factory is a standalone, pinned Open Design edition with a secure mail-to-project
foundation. The accepted Factory Core-session boundary and mounted-volume repairs
are merged through GitHub PRs #37 through #42. Canonical Mac, GitHub, Forgejo,
and the workstation are synchronized at
`01eee2349d2ee8dd1a1bb07bfeb3e9c98fd96a05`. The canonical workstation deploy
completed on that source line: the Factory app, proxy, Core-backed auth gateway,
and unprivileged mail intake are healthy. Factory is public at
`https://shinrai.shristyverse.com/factory`; Core is the only authentication
authority, while Corporate and Education remain separate Core products. This
release is an intake and filing foundation, not a production CAD system.

The earlier `c6a0954329650c6df8efa1084c4e797187b40583` reconciliation is
historical only. The current release record is the exact `main` SHA above.
Factory no longer uses a separate Basic Auth edge: Core's active password-auth
operator session is required to mint its short-lived Factory session.

## Completed In The Mainline Candidate

- Open Design `0.14.2` is pinned at commit
  `4567a0d57557b29eb79ef1f7a40826f2b801d982`; SHINRAI changes are reproducible
  edition patches rather than edits to the upstream submodule.
- Factory is isolated from Corporate and Education, with its own deployment,
  data, backup, health, and egress boundaries.
- The active product surface is limited to Drawing review, Design workspace,
  and Engineering review. Manufacturing exports and unverified 3D claims remain
  disabled.
- Mail intake preserves byte-exact RFC822 evidence and content-addressed
  attachments. Replay is idempotent and malformed or oversized input is bounded.
- Provider-neutral mail contracts include Gmail history/full-sync behavior and a
  Graph-compatible test adapter. Live provider credentials are not yet qualified.
- A relational client/project catalog owns business identity. Explainable sender,
  domain, and project-alias candidates are generated, but assignment requires a
  human compare-and-swap confirmation.
- Confirmed filing creates immutable, message-specific OS-like paths and emits
  metadata-fenced evidence records.
- Promotion is crash-atomic: business state and queue publication cannot expose a
  partially promoted attachment.
- The evidence frontier and crash-atomic promotion schema now converge at
  integrated schema v4. Exact released-main, v0, v1, v2, and integrated stores
  migrate fail-closed; only committed promotion evidence is visible to indexers.
- Online evidence publication is append-only and capacity-bounded. Orphan
  inspection and removal require a quiesced service and a matching verified
  backup inventory.
- Legacy owner-owned SQLite files in read-only `0640`/`0644` modes are
  descriptor-normalized to `0600` before backup inspection or migration;
  writable, linked, replaced, foreign, and symbolic files remain rejected.
- Legacy owner-owned `raw` and `attachments` roots in non-writable
  `0750`/`0755` modes are descriptor-normalized to `0700`; deployment requires
  the mail evidence sidecar to report ready, not merely healthy.
- English-only and Japanese-only product modes remain explicit.

## Verification Completed

- Factory Python mail, routing, migration, recovery, and promotion suite:
  188 passed.
- Factory deployment/helper Node suite: 16 passed.
- Operator verifier: 6 passed.
- Core auth boundary focused gate: passed.
- Project layout, Bash syntax, and `git diff --check`: passed.
- The four edition patches apply to the exact Open Design pin with
  `--unidiff-zero --recount --whitespace=error-all`.
- The reconstructed production Docker image completes its focused web tests,
  daemon TypeScript build, Next.js production build, and runtime image assembly.

The canonical workstation deployment additionally completed the full 190-case
Factory Python suite, a verified Factory backup snapshot, pinned Open Design
image build, runtime network isolation checks, and mail readiness. A generated
operator password is held only in a `0600` WS secret file; `product.env` stores
only its file reference. A Core password session received `200` from
`/auth/factory/session`, passed the Factory gateway with `200`, and the same
gateway rejected an unauthenticated request with `401`.

The prior Factory demo database was integrity-clean but had schema version `0`
with an unrecognized fingerprint, so it correctly failed closed. Its complete
volume was archived with SHA-256 before a clean supported Factory mail store was
initialized. This was a demo-only `exhibition-demo-client` store; it was not a
Corporate or Education data migration.

## Not Completed Or Not Accepted

| Gate | Current state | Acceptance requirement |
| --- | --- | --- |
| External mail provider | The Factory mail service, manual intake contracts, catalog, routing, and filing workflow are live. No Factory IMAP, Gmail, or Graph credentials are configured. | Configure a least-privilege Factory mailbox, then verify provider cursor recovery, replay, and a real inbound message without weakening evidence controls. |
| Human browser action replay | Computer Use could capture the Chrome desktop but its action endpoint returned `noWindowsAvailable` for every click/navigation attempt in this session. | Re-run desktop and mobile visual login-to-Factory checks when the Computer Use action service is available; this is tooling-blocked, not a known product failure. |
| Human approval signer | Core authentication gates Factory entry, but Factory has no isolated human-approval signer for downstream concept activation or manufacturing. | Immutable human principal, isolated signer, complete source/evidence hash binding, revocation tests, and cross-actor export validation. |
| Release hardening | Rejected: locale/string compatibility, global raw-path ordering, and BOM preservation defects remain. | Fix all three findings and rerun backup, rollback, migration, and strict-v3 compatibility tests. |
| CI release gate | Focused corrections pass, but the full Core, Factory, hosted, and browser matrix was not completed or committed. | One reproducible required workflow on the exact release SHA, including failure-identity tests. |
| Live mail providers | Gmail OAuth is credential-ready; Graph is contract-tested only. | Gmail history/push and Graph delta qualification with cursor recovery, replay, and least-privilege evidence. |
| GBrain v2 | Queue records exist; no active metadata-filtered index worker is claimed. | Idempotent worker, tenant/client/project filters, deletion policy, retrieval provenance, and zero cross-client leakage. |
| Page understanding | No accepted page-ordered OCR/VLM review pipeline in the reset product. | Page-by-page evidence ledger, editable reconstruction, uncertainty display, review hash, and corpus evaluation. |
| Deterministic CAD | Not present in the reset product. | Confirmed SketchIR, constraint validation, deterministic B-rep generation, STEP/DXF validation, and zero-false-ready corpus gate. |
| Quotations | Deliberately future scope. | Client-approved rules, templates, costing inputs, approval policy, and audit trail. |

## Delivery Sequence

1. Configure and qualify the external Factory mailbox with cursor recovery and
   replay proof.
2. Prove a restore drill, rollback, desktop/mobile, English/Japanese, and live
   mailbox behavior on the deployed SHA.
3. Replace the Core-entry operator identity with an isolated, immutable approval
   signer for downstream manufacturing-adjacent actions.
4. Repair release hardening and make the exact-SHA CI matrix mandatory.
5. Activate GBrain v2 indexing and page-ordered document review with labeled
   routing and extraction gates.
6. Add deterministic CAD only after operator-confirmed geometry can pass corpus
   topology and dimension checks. Add quotation rules last.

## Product Rule

No model output becomes business truth, project assignment, human approval, or
manufacturing geometry without deterministic evidence binding and the required
human checkpoint. Confidence labels cannot substitute for those gates.
