# Shinrai Design plug-and-play agentic chat

Every SHINRAI product declares its Grok Build ACP topology in
`products/<product>/AI/agentic-chat.json`. Product data, sessions, credentials,
and approval systems remain isolated. Shinrai Design is a shared platform
contract, not a shared tenant or unscoped agent process.

## Contract

Each profile declares:

- a local-only adapter, transport, and `shinrai-genius` model alias;
- a bounded-review mesh with one primary and no more than two reviewers;
- a maximum of two parallel reviewers, each read-only;
- whether only the primary may reconcile/write the resulting review artifact;
- explicit web, remote-fetch, external-MCP, and approval-authority policy.
- deterministic schema-v2 task routes, each bound to one validated skill
  package, the expected SHA-256 of its exact `SKILL.md` bytes, the covered
  edition capabilities, and an explicit projection to edition-manifest tasks.

The contract is deliberately conservative. More parallel agents are not an
automatic improvement: reviewer work is admitted only for multi-page evidence,
conflicting evidence, proposed geometry/actions, sensitive data, or assessment
work. A simple task stays single-agent.
Reviewer output is advisory untrusted data; it never authorizes an external
action, CAD export, or approval.

Skill discovery is deliberately disabled in agent definitions. The product
adapter selects the declared `task_id`, rejects unknown tasks, and injects the
same skill contract into the read-only reviewers and primary reconciliation.
Reviewer permissions remain read-only even when the selected skill can prepare
a draft through the primary. The shared executor validates and loads the skill,
recomputes its exact digest before starting any agent, and fails closed on
drift. Every reviewer and primary invocation records that value as
`skill_sha256`. The registry also verifies that every pinned edition task maps
exactly once to the same skill ID and digest; edition package integrity remains
a distinct `skill_package_sha256` assertion.

## Current products

| Product | Task skills | Review topology | Boundary |
| --- | ---: | --- | --- |
| Corporate | 4 | bounded knowledge + action-risk review | Corporate approval executor; local-only |
| Education | 4 | bounded rubric + learner-data review | Education approval executor; local-only |
| Factory | 5 | bounded parallel evidence + geometry review | isolated Factory signer; local-only |

Factory is active. Corporate and Education are replacement candidates built on
the same Shinrai Design contract; their retired workflow runtime remains a
temporary rollback lane until live shell, history, retrieval, connector, and
approval acceptance is complete. The rollback lane is stopped during the soak
and is never mixed into the candidate editions.

The retirement soak is release-bound rather than container-stop-bound. A
validated `shinrai.design-soak.v1` record must identify the exact root,
platform, model artifact, public acceptance digest, and legacy stop evidence.
Retirement preflight fails closed when that record is missing, altered, or
belongs to any earlier deployment.

Factory's profile is checked against the Grok Build runtime configuration and
the Factory deploy preflight. Its two reviewers are `evidence-auditor` and
`geometry-skeptic`; the Factory orchestrator is the sole reconciliation/writer
role.

## Add a future product

1. Copy `products/design-edition.profile.template.json` to the new product's
   `design-edition.json` and replace every placeholder.
2. Copy `products/agentic-chat.profile.template.json` to its
   `AI/agentic-chat.json`, then add both profile paths and
   `"design_platform": "shinrai-design"` to `product.json`.
3. Initialize a concise product task skill under
   `platforms/shinrai-design/skills/` with `skill-creator`, author its
   `SKILL.md`, keep `agents/openai.yaml`, and validate it with
   `quick_validate.py`.
4. Add the task route, its exact `skill_sha256`, explicit `edition_tasks`, and
   every covered edition capability to the agent profile. Validation must show
   that the union of skill capabilities exactly matches the edition manifest
   and that every edition task has one root projection.
5. Create the referenced primary and reviewer definitions under
   `platforms/shinrai-design/agents/`.
6. Retain Grok Build + ACP and the local `shinrai-genius` alias.
7. Define the narrowest topology. For a bounded review, allow no more than two
   read-only roles and set `primary_is_sole_writer` to `true`.
8. Implement that product's adapter and authority boundary, then run the
   registry and its product-specific end-to-end test before deployment.

```bash
node ops/agentic-chat-profiles.mjs template
node ops/shinrai-design-editions.mjs template
node ops/shinrai-design-editions.mjs validate
node ops/agentic-chat-profiles.mjs validate
node --test ops/tests/agentic-chat-profiles.test.mjs
```

`executeBoundedReview()` in `ops/agentic-chat-profiles.mjs` is the reusable
reference executor for integration tests and future adapters. It starts
selected reviewer calls concurrently, fences them read-only, bounds reports,
then gives only the primary an immutable reconciliation packet. It never
executes a human-authorized action itself.

For an ACP-backed runtime image, run the real isolated-network mesh check as
well. It executes every declared task skill through two real reviewer ACP
sessions in parallel and a real primary reconciliation session, backed only by
a disposable local mock bridge:

```bash
SHINRAI_GROK_E2E_IMAGE=<built-runtime-image> \
  node --test ops/tests/agentic-chat-acp.e2e.mjs
```
