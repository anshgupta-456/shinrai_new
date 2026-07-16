# Shinrai Design

Shinrai Design is the common workspace, agent, preview, artifact, and project
platform for every SHINRAI product. A product is an edition, not a fork.

The shared core owns:

- the Grok Build ACP runtime and local `shinrai-genius` model route;
- project, chat, preview, file, and artifact primitives;
- deterministic task-to-skill routing with validated skill packages;
- bounded multi-agent orchestration with at most two read-only reviewers;
- edition loading, public branding, and product/tenant isolation contracts.

Each `products/<product>/design-edition.json` owns its route, capabilities,
data namespace, approval authority, and agent profile. Product actions remain
behind the product's authenticated API and human-approval boundary. Reviewer
output is advisory and cannot approve, send, grade, publish, export, or release.

Every agent profile maps each declared capability to an explicit task skill
under `skills/`. Automatic discovery is disabled: the adapter selects exactly
one declared task and injects its validated `SKILL.md` into the reviewers and
primary. Corporate owns four skills, Education owns four, and Factory owns
five. Edition validation fails when any capability lacks skill coverage.

Corporate and Education remain `candidate` editions until their replacement
workflow APIs, session history, GBrain retrieval, and approval loops pass live
browser acceptance through this shell. Stopped legacy services are rollback
state outside Shinrai Design and are not valid compatibility engines.

Factory is the first active edition. Grok Build over ACP is its sole declared
agent engine; the accepted drawing, evidence, and CAD workflow remains intact.

Private source provenance and license records are retained outside public
edition contracts. They must never be used as product or UI branding.
