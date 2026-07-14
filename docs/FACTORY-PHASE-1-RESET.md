# Factory Phase 1 reset

Date: 2026-07-12; security boundary corrected 2026-07-13

## Decision

Factory restarts on the unmodified
[`nexu-io/open-design`](https://github.com/nexu-io/open-design) application,
pinned at `4567a0d57557b29eb79ef1f7a40826f2b801d982` (package version `0.14.2`,
Apache-2.0).

The submodule remains byte-clean and replaceable. SHINRAI applies one reviewed,
zero-context edition patch to an ephemeral archive during image build. Product
skills, runtime isolation, and deployment assets live under
`deploy/factory-open-design/`; they are not committed into the upstream tree.

The previous RFQ, email intake, document extraction, CAD, mesh, quotation,
Factory GBrain, and Factory agent implementation is removed from the active
source and runtime. It is not a compatibility layer and is not available behind
a feature flag.

## Phase 1 workflow

Phase 1 is a focused engineering review workspace with three workflows:

1. **Drawing review:** accepts PDF, PNG, JPEG, and WebP evidence; deterministically
   stages every page; reads pages in source order with the local vision model;
   records provenance; and creates one editable HTML checkpoint.
2. **Design workspace:** coordinates source evidence, requirements, unresolved
   decisions, and the next editable review action.
3. **Engineering review:** audits source coverage, dimensions, assumptions,
   claims, interaction quality, editability, and the non-manufacturing boundary.

Every drawing checkpoint remains editable and non-manufacturing. Browser-local
revise, reject, and reset controls are review aids only. They do not persist or
imply a human decision.

Issue #22 blocks downstream concept activation and human-decision persistence.
The previous same-UID HMAC design was forgeable because the agent shell and key
shared one Unix identity and filesystem boundary, and it did not bind complete
source/evidence identity. The clean baseline therefore contains no signer key,
chat-confirmation parser, decision-mint route, concept skill, concept button, or
downstream geometry workflow. Reintroduction requires the isolated human-
approval signer and complete evidence binding specified by issue #22.

The app and generated drawing-review controls support English-only and
Japanese-only operation. Generic upstream marketplaces, cloud onboarding,
analytics, media tools, design catalogues, and unrelated skills are absent from
the runtime.

## Current boundary

Phase 1 does **not** provide downstream concepts, deterministic B-Rep CAD,
STEP/DXF output, meshes, toolpaths, manufacturing release, quotation
calculation, email intake, deterministic client/project filing, Factory GBrain,
or human authorization. HTML files are editable source-review aids. Those
capabilities must arrive as separately verified slices instead of being implied
by the interface.

Later phases will be implemented one workflow at a time:

1. Email retrieval and case intake.
2. Deterministic client/project folder creation and attachment storage.
3. GBrain indexing and evidence retrieval for eligible Factory sources.
4. Deterministic CAD kernel, dimensional/topology verification, and revision.
5. Quotation planning after client rules and templates are agreed.

## Clean reconstruction provenance

Issue #17 reconstructs this baseline from exact `origin/main`
`db268ec29320efb7ed2e71b2e8f8c2ba0393cea5`. The blocked PR #4 head
`aeafddfc6b9fa086b81b2380f35ca1a0038b0ba8` is used only as a file-level
reference; its commits are not merged, rebased, or cherry-picked. The clean
candidate carries no PR #5/#6 mail intake or routing additions.

The live evidence below is retained verbatim as historical evidence for the
original 2026-07-12 reference release. Its signer and concept observations are
superseded by the issue #22 security correction above and are not capabilities
of this baseline. It does not prove that the clean reconstruction SHA was
deployed. The parent release lane must rerun the architecture and deployment
gates before integration.

## Verified release evidence

The 2026-07-12 workstation release was validated against the deployed runtime,
not only the source tree:

- the edition patch applies to a clean upstream archive and reproduces the
  reviewed edition files byte-for-byte;
- daemon review/evidence controls, web UI tests, type checks, and production
  builds pass; the deploy runs again under the supported Node 24 image;
- a real two-page client PDF was staged and read in page order before its
  editable review, confirmation, 3D concept, and engineering-review gate;
- a real source-page image was staged through the UI, and the system refused a
  premature confirmation until the missing evidence ledger existed;
- a later repair turn was allowed even though the conversation history
  contained the earlier confirmation, then the ledger was written, reread, and
  the exact review was signed successfully;
- desktop and 390-pixel mobile workspaces render without horizontal overflow;
  mobile switches between full-width Agent and Preview surfaces;
- all temporary verification projects were deleted after evidence capture, so
  the released workspace opens without sample or test jobs;
- workstation product smoke is green, the updated campus doctor reports
  `12 ok, 0 fail`, and Corporate/Education public routes remain reachable.

Historically, the live review also caught and removed a misleading post-
confirmation offer of a CAD artifact. That reference release then allowed only
a `3D concept review`; the clean baseline removes that path entirely pending
issue #22, and manufacturing CAD remains blocked.

## Isolation

Corporate and Education remain in the shared SHINRAI Core stack. Factory owns a
separate application, volume, deployment compose file, hostname, and lifecycle.
No Factory product token, route, database, GBrain, or runtime remains in Core.
The Factory volume is snapshot independently, SQLite-verified, and then included
in the existing dual-restic campus backup.

Git history is retained for auditability; the reset removes the old Factory from
the current tree and deployment rather than rewriting shared repository history.

## Hosting decision

The Sites project list was checked again on 2026-07-12 and contained no existing
Factory site to reuse. No duplicate Sites project is created: Factory is a
stateful, privileged on-prem application with a local model and persistent
daemon data, so the workstation deployment is authoritative. The public
hostname is a secure tunnel into that deployment, not a second cloud runtime.
