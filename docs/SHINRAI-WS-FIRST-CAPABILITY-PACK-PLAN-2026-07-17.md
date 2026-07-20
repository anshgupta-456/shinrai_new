# Shinrai WS-First Capability Pack Plan

**Date:** 2026-07-17
**Status:** Design of record for the modular rebuild
**Producer:** SHRISTYVERSE G.K. / Built by Shinrai

## 1. Operating truth

SHINRAI has three distinct environments. Passing in one environment never
proves another environment.

| Environment | Authority | Permitted responsibilities |
|---|---|---|
| Mac: `/Users/shivashish/Desktop/SHINRAI-WS` | Source-control workstation | Edit, review, commit, create signed source bundles, initiate WS jobs, and inspect evidence |
| WS: `/home/dev/projects/shinrai-ws` | Authoritative build and runtime appliance | Build OCI images, run tests, serve models, deploy candidates, hold product-local data, run browser/API/security gates, publish release evidence |
| Client devices | Acceptance surface | Test `https://shinrai.shristyverse.com` through desktop/mobile browsers and supported companions |

The Mac must not be treated as the product runtime or as proof of client
behavior. Local Mac tests are fast source checks only. A feature is complete
only when the exact committed graph is deployed on the WS and accepted through
the public application from real client devices.

## 2. Target architecture

```mermaid
flowchart LR
    M["Mac canonical source workspace"] -->|"committed graph and signed bundle"| W["WS build and release controller"]
    W --> R["Signed OCI pack registry"]
    R --> C["Corporate bundle"]
    R --> E["Education bundle"]
    R --> F["Factory bundle"]
    C --> P["shinrai.shristyverse.com"]
    E --> P
    F --> P
    P --> D["Real client desktop and mobile devices"]
    R --> O["Customer on-prem bundle"]
```

Shinrai Design is the shared shell. Shinrai Build is the bounded ACP agent
orchestrator. Business functions are independently versioned **Shinrai
Capability Packs**.

MCP is the agent-facing protocol of a pack; it is not the whole service. Each
pack owns its native UI, domain API, restricted MCP adapter, storage contract,
policy, skills, deployment assets, and verification suite.

## 3. Capability Pack contract

Every pack must use this source layout:

```text
packs/<pack-id>/
├── pack.yaml
├── service/          # domain API and persistence
├── mcp/              # read, search, analyze, and draft tools
├── ui/               # native UI plus Shinrai theme adapter
├── policy/           # scopes, network, risk, and approval declarations
├── skills/           # immutable task skills and digests
├── deploy/           # OCI, Compose, Helm, and air-gap overlays
├── tests/            # contract, security, WS, and browser journeys
└── legal/            # licenses, provenance, source offers, and SBOM inputs
```

`pack.yaml` declares:

```yaml
schema: shinrai.capability-pack.v1
pack_id: mail
display_name: Shinrai Mail
pack_version: 1.0.0
platform_contract: 1
images: []
ui_module: mail
mcp_server: shinrai-mail-mcp
scopes: []
skills: []
data_volumes: []
credential_classes: []
network_classes: []
approval_actions: []
health_checks: []
acceptance_journeys: []
legal_records: []
```

Pack validation fails closed when a declared tool has no skill, an external
effect lacks an approval action, credentials are visible to the MCP process,
the UI lacks the pinned Shinrai Design theme contract, or the image/SBOM/signature
does not match the bundle lock.

## 4. Capability catalog

| Pack | Domain service | MCP authority | Human-only authority |
|---|---|---|---|
| Shinrai Mail | IMAP sync, folders, threads, attachments, drafts | Search/read/summarize/create draft | SMTP send |
| Shinrai Calendar | Local calendar, CalDAV sync, recurrence, conflicts | Read/plan/create event draft | CalDAV mutation |
| Shinrai Meeting | Device pairing, transcript sync, retention, minutes drafts | Read transcript/summarize/create minutes draft | Recording consent and minutes writeback |
| Shinrai Files | Blob and document lifecycle | Read/search/upload draft metadata | Delete, publish, or export where regulated |
| Shinrai Knowledge | Product-local GBrain and citations | Search/retrieve/source inspection | Corpus administration |
| Shinrai Memory | Product-local ledger and GBrain mirror | Recall/inspect/propose consolidation | Forget and policy-sensitive consolidation |
| Shinrai Approvals | Draft, consequence, receipt, audit, execution state | Create/read approval drafts | Confirm and execute external effects |
| Shinrai Grading | Rubrics, submissions, deterministic score calculation | Analyze/evidence/grade draft | Grade commit |
| Shinrai Exams | Source-grounded exam and answer-key authoring | Author/validate/publish draft | Exam publication |
| Shinrai Drawing Review | Page-ordered evidence and editable review | Extract/reconcile/review | Evidence acceptance |
| Shinrai Engineering Review | Geometry and manufacturability critique | Read-only review | Engineering disposition |
| Shinrai CAD | Constrained non-manufacturing draft generation | Prepare signed CAD request only | Fresh re-authentication and one-use execution |

No MCP server may send mail, mutate a remote calendar, persist meeting minutes,
commit grades, publish exams, release engineering work, or execute CAD. Those
actions stay in isolated approval executors that never share an agent network.

## 5. Product assembly

Products are versioned bundle manifests over signed packs:

```yaml
schema: shinrai.product-bundle.v1
product: corporate
platform:
  design_sha: <exact-commit>
  build_runtime: shinrai-build-acp
  model_alias: shinrai-genius
  model_artifact_digest: <exact-digest>
packs:
  - mail@<digest>
  - calendar@<digest>
  - meeting@<digest>
  - files@<digest>
  - knowledge@<digest>
  - memory@<digest>
  - approvals@<digest>
isolation:
  data_namespace: corporate
  credentials: dedicated
  gbrain: dedicated
  memory: dedicated
  sessions: dedicated
```

Initial bundle matrix:

| Edition | Packs |
|---|---|
| Corporate | Mail, Calendar, Meeting, Files, Knowledge, Memory, Approvals |
| Education | Files, Knowledge, Memory, Grading, Exams, Approvals |
| Factory | Files, Knowledge, Factory Memory adapter, Approvals, Drawing Review, Engineering Review, CAD |

Education communication packs remain absent at route, API, MCP, network, and
credential layers. Factory keeps its accepted standalone path and data plane.

## 6. Repository topology

The workspace should converge on these source repositories:

1. `SHINRAI-WS`: deployment superproject and exact repository/image locks.
2. `SHINRAI-DESIGN`: shell, theme SDK, identity interfaces, bundle loader,
   Shinrai Build ACP adapter, and pack contracts.
3. `SHINRAI-CAPABILITIES`: private monorepo for independently built private
   packs. A monorepo reduces checkout sprawl without coupling runtime images.
4. `SHINRAI-MAIL-CALENDAR`: public AGPL pack repository with corresponding
   source and notices.
5. `SHINRAI-CORPORATE`, `SHINRAI-EDUCATION`, and `SHINRAI-FACTORY`: thin
   product manifests, vocabulary, navigation, product skills, and journeys.
6. Exact upstream vendor submodules remain pinned only where license and
   reproducibility require them.

The WS superproject pins every source commit and every built OCI digest. A
client bundle never follows a branch or a floating image tag.

## 7. WS-first build and release pipeline

### Phase 0 — freeze and reconcile

1. Preserve the current dirty root and submodule graph.
2. Finish repository locks for the exact Design and edition commits.
3. Push every candidate branch to GitHub and Forgejo.
4. Create and verify Git bundles before removing any duplicate Mac checkout or
   old worktree.
5. Record the WS runtime, model, retrieval, and deployment baseline.

### Phase 1 — create the pack SDK

1. Add the `shinrai.capability-pack.v1` schema and validator to Shinrai Design.
2. Build the product assertion and scope-verification SDK.
3. Build a restricted MCP transport SDK with tool, task, skill, product,
   tenant, model, and audit bindings.
4. Build the Shinrai theme adapter SDK for native UIs.
5. Build approval-draft and executor interfaces without granting execution to
   agents.
6. Add pack contract, SBOM, license, secret-custody, and network tests.

### Phase 2 — extract existing services without redesigning them

1. Promote Mail/Calendar from the Corporate subtree to the public standalone
   pack repository while retaining its native UI.
2. Convert the existing Meeting companion and web projection into the Meeting
   pack while retaining Meetily-derived recording and transcript surfaces.
3. Convert Education Assessment into independent Grading and Exams packs.
4. Package Files, Knowledge, Memory, and Approvals from their existing service
   boundaries.
5. Wrap accepted Factory components as packs without modifying the pinned
   Factory engine or relocating Factory data.
6. Add a restricted MCP facade to each pack only after its service contract is
   stable.

### Phase 3 — assemble the three products

1. Replace edition-specific service wiring with bundle manifests.
2. Generate navigation and routes only from admitted packs.
3. Give every product dedicated data, blob, GBrain, Memory, session, credential,
   signing-key, and approval volumes.
4. Use one physical GPU model server only behind stateless product-specific
   proxies.
5. Require every visible agent result and product surface to carry Shinrai
   attribution; upstream names stay in legal/provenance surfaces only.

### Phase 4 — WS build and automated acceptance

For an exact committed graph, the Mac initiates one WS release job. The WS:

1. Reconstructs every repository and vendor pin from locks.
2. Verifies source and patch digests.
3. Builds signed OCI images and SBOMs.
4. Verifies the Gemma model alias and exact artifact digest.
5. Runs unit, integration, pack contract, identity, cross-product isolation,
   SSRF, IDOR, secret-custody, approval, backup, and restore tests.
6. Deploys candidate routes on isolated internal ports.
7. Runs real Shinrai Build ACP tasks and records only bounded attestations.
8. Publishes a machine-readable release evidence manifest.

Mac-only green tests cannot satisfy this phase.

### Phase 5 — client-device browser acceptance

After WS gates pass, expose candidate routes through the real ingress. Test from
client desktop and mobile devices against `https://shinrai.shristyverse.com`:

1. Login, launcher, memberships, product switching, EN, and JA.
2. Corporate Mail, Calendar, Meeting, Knowledge, Memory, and Approvals.
3. Education Knowledge, Grading, Exams, Memory, and Approvals; communication
   routes must return 404.
4. Factory drawing evidence, reviewers, re-authentication, and constrained CAD.
5. Responsive layout, accessibility, native UI theming, and Shinrai branding.
6. Cross-product token replay, data, cookies, credentials, sessions, tools, and
   memory isolation.

Browser proof must record public URL, deployed root SHA, pack digests, model
digest, device/browser class, journey result, and evidence timestamp.

### Phase 6 — soak, promotion, and legacy retirement

1. Start the 24-hour soak only after every automated and client-device journey
   passes.
   Record that start with `ops/ws-shinrai-design-soak.mjs start` and the
   cryptographic digest of the completed acceptance evidence. The immutable
   soak record binds the exact root SHA, Shinrai Design platform SHA, approved
   `shinrai-genius` artifact digest, public URL, and legacy-container stop
   evidence. Any release drift, missing record, timestamp tampering, or model
   change restarts the gate rather than inheriting elapsed time from an older
   deployment.
2. Observe health, queues, model latency, connector state, meeting sync,
   approval failures, memory maintenance, and boundary violations without
   logging prompt contents.
3. Promote the exact candidate graph after an uninterrupted soak.
4. Keep old Corporate/Education stopped but intact during the soak.
5. Run the separately approved destructive inventory-hash wipe only after
   promotion. Factory resources are an explicit negative deletion set.

## 8. On-prem customer packaging

The WS produces customer bundles; the Mac does not build them directly.

Each bundle includes:

- Signed OCI images by digest.
- Product and pack lock manifests.
- Docker Compose for single-node installations.
- Helm charts for customer Kubernetes installations.
- Air-gapped image archive and verification utility.
- Hardware and GPU profile.
- Customer-local secret minting utility.
- Backup, restore, upgrade, rollback, health, and support tools.
- SBOM, licenses, source offers, and reproducible-build evidence.
- An acceptance runner that the customer executes from its own devices.

Customer selection is manifest-driven: a client can purchase any admitted set
of packs without receiving undeclared routes, MCP tools, credentials, networks,
or data volumes.

## 9. Mac workspace consolidation

### Canonical keep

- `/Users/shivashish/Desktop/SHINRAI-WS`
- Its pinned submodules and the exact vendor commits required to reconstruct a
  release.
- The legacy `projects/shinrai` source until the replacement products complete
  public acceptance, 24-hour soak, promotion, and approved wipe.

### Archive, verify, then remove

The following clean standalone checkouts are older ancestors of the embedded
canonical candidates and should be removed only after the newer branches are
pushed to both remotes and verified Git bundles exist:

- `/Users/shivashish/Desktop/SHINRAI-DESIGN`
- `/Users/shivashish/Desktop/SHINRAI-CORPORATE`
- `/Users/shivashish/Desktop/SHINRAI-EDUCATION`
- `/Users/shivashish/Desktop/SHINRAI-FACTORY`
- `/Users/shivashish/Desktop/SHINRAI-MAIL-CALENDAR`

The four inactive Factory worktrees under
`/Users/shivashish/.codex/worktrees/f9f1/` require the same bundle-and-verify
procedure before `git worktree remove` and prune.

### Migrate, then remove from the canonical tree

- `platforms/shinrai-design`: migrate unique schemas, agents, and skills into
  `SHINRAI-DESIGN` or the edition repositories; remove the compatibility copy
  after coverage tests pass.
- `projects/Corporate` and `projects/Education`: replace the tiny compatibility
  placeholders with product bundle entrypoints, then remove them after layout
  and documentation gates are updated.
- `products/*`: retain as the human ownership map, but make each entry point to
  its thin product bundle rather than the legacy shared implementation.

### Generated cleanup

After source reconciliation, remove and regenerate on demand:

- Mac `node_modules`, `.next`, `.pytest_cache`, build targets, coverage output,
  temporary browser artifacts, and reconstructed vendor build output.
- Never remove Git object stores, model files, product data, or evidence based
  only on disk size.

## 10. Cleanup safety gate

A cleanup candidate may be deleted only when all conditions are true:

1. The path is classified in a reviewed inventory.
2. `git status` is clean or every change is intentionally preserved.
3. Its HEAD is an ancestor of the canonical retained commit, or all unique refs
   have been preserved.
4. The retained commit exists on GitHub and Forgejo.
5. A local Git bundle is created and `git bundle verify` passes.
6. No active worktree, submodule gitdir, deploy script, or repository lock
   references the path.
7. The canonical layout and repository reconstruction tests pass afterward.

Deletion happens in small classes, with verification after each class. Legacy
Corporate/Education product source and data are not part of ordinary Mac
workspace cleanup; they follow the post-soak destructive retirement gate.

## 11. Definition of done

The modular rebuild is complete only when:

- Every capability is independently buildable and deployable on the WS.
- Every product is assembled solely from signed pack locks.
- A custom customer pack selection deploys without undeclared capabilities.
- All agent actions run through Shinrai Build and the approved Shinrai Genius
  model contract.
- Consequential actions remain human-approved outside MCP authority.
- Product data, GBrain, Memory, credentials, tools, and sessions remain isolated.
- Real client devices pass public Corporate, Education, and Factory journeys.
- The exact candidate completes the 24-hour soak.
- GitHub, Forgejo, Mac locks, and the WS checkout identify the same graph.
- Duplicate Mac checkouts and obsolete worktrees are safely removed.
- Legacy Corporate/Education are wiped only through the separately gated,
  Factory-excluding retirement procedure.
