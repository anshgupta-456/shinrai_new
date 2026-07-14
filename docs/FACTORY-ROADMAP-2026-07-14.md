# Factory Release Roadmap - 2026-07-14

## Release Position

Factory is a standalone, pinned Open Design edition with a secure mail-to-project
foundation. The evidence/provenance integration and legacy-mode migration are
merged on GitHub `main` through PRs #31 and #32. The first canonical workstation
deployment stopped before Compose or data cutover because the reconstructed
daemon did not compile; PR #33 repaired that reconstruction and is the accepted,
synced production source. A follow-up mounted-volume repair is draft PR #34
only: two independent reviews found a remaining P2 runtime-identity hard-link
race, so it is not accepted, merged, or deployed. The public Factory edge is
reachable behind Basic Auth, but its mail sidecar remains on a temporary
accepted-catalog rollback image until PR #34 is corrected and independently
accepted. This release is an intake and filing foundation, not a production CAD
system.

On 2026-07-14, the pre-roadmap acceptance commit
`c6a0954329650c6df8efa1084c4e797187b40583` was reconciled across GitHub,
Forgejo, the canonical Mac checkout, and the workstation. The current
roadmap-bearing `main` commit is recorded in the release audit. Human browser
audit confirmed the Factory Basic Auth edge and the bilingual
Corporate/Education login surface.
Canonical assistant routes redirect to login, while bare `/corporate` and
`/education` return 404 and require a route-level fix.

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

These are source and reconstruction gates. The integrated release has not yet
completed the canonical workstation deploy, restore drill, or live-provider and
browser acceptance pass.

Draft PR #34 additionally reached Factory Python 193/193, Factory/Open Design
Node 17/17, Core auth 28/28, and operator auth 6/6, but its P2 review finding
invalidates those results as a release acceptance signal.

## Not Completed Or Not Accepted

| Gate | Current state | Acceptance requirement |
| --- | --- | --- |
| Docker volume bootstrap | PR #33 repaired the reconstruction build. Draft PR #34 addresses the named-volume bootstrap and read-only runtime root, but independent review found a remaining live hard-link race for `data-directory.identity`. | Retain and continuously validate the published identity descriptor before data-anchor publication and on every guarded operation; add race coverage, obtain independent exact-head acceptance, merge through GitHub `main`, then repeat the canonical WS deploy. |
| Product entry routes | `/corporate` and `/education` return 404, although `/corporate/assistant` and `/education/assistant` correctly redirect to the bilingual login surface. | Provide product-root redirects or landing routes and verify desktop/mobile login entry for both products. |
| Human approval signer | Rejected: a Basic Auth principal can be remapped through mutable ACL state, and export checks do not bind all routing/promotion actors. | Immutable human principal, isolated signer, complete source/evidence hash binding, revocation tests, and cross-actor export validation. |
| Release hardening | Rejected: locale/string compatibility, global raw-path ordering, and BOM preservation defects remain. | Fix all three findings and rerun backup, rollback, migration, and strict-v3 compatibility tests. |
| CI release gate | Focused corrections pass, but the full Core, Factory, hosted, and browser matrix was not completed or committed. | One reproducible required workflow on the exact release SHA, including failure-identity tests. |
| Live mail providers | Gmail OAuth is credential-ready; Graph is contract-tested only. | Gmail history/push and Graph delta qualification with cursor recovery, replay, and least-privilege evidence. |
| GBrain v2 | Queue records exist; no active metadata-filtered index worker is claimed. | Idempotent worker, tenant/client/project filters, deletion policy, retrieval provenance, and zero cross-client leakage. |
| Page understanding | No accepted page-ordered OCR/VLM review pipeline in the reset product. | Page-by-page evidence ledger, editable reconstruction, uncertainty display, review hash, and corpus evaluation. |
| Deterministic CAD | Not present in the reset product. | Confirmed SketchIR, constraint validation, deterministic B-rep generation, STEP/DXF validation, and zero-false-ready corpus gate. |
| Quotations | Deliberately future scope. | Client-approved rules, templates, costing inputs, approval policy, and audit trail. |

## Delivery Sequence

1. Correct and independently re-review the PR #34 runtime-identity race.
2. Merge the accepted repair through GitHub `main`, synchronize Forgejo, Mac,
   and WS, then deploy that exact SHA to the canonical workstation.
3. Prove backup, restore, rollback,
   desktop/mobile, English/Japanese, and live mailbox behavior.
4. Repair product-root entry routes and verify human browser paths.
5. Replace mutable operator identity with an isolated, immutable approval signer.
6. Repair release hardening and make the exact-SHA CI matrix mandatory.
7. Activate GBrain v2 indexing and page-ordered document review with labeled
   routing and extraction gates.
8. Add deterministic CAD only after operator-confirmed geometry can pass corpus
   topology and dimension checks. Add quotation rules last.

## Product Rule

No model output becomes business truth, project assignment, human approval, or
manufacturing geometry without deterministic evidence binding and the required
human checkpoint. Confidence labels cannot substitute for those gates.
