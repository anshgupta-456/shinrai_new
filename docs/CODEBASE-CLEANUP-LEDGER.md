# Codebase Cleanup Ledger

**Branch:** `codex/factory-project-workflow-hardening`

## Current classification

| Path or component | Class | Reason |
| --- | --- | --- |
| `projects/shinrai/{BE,frontend,agents,brain,ingest,asr}` | keep | active Corporate/Education implementation |
| `projects/Factory` | wrap | pinned engine; never edited by SHINRAI patches |
| `deploy/factory-open-design` | keep | active standalone Factory integration and deployment |
| `products/{corporate,education,factory}` | keep | canonical four-surface ownership entrypoints |
| `domains/` | keep | cross-product engineering ownership views |
| `ops/ws-qwopus-fastlane.sh` | delete | retired GPU service; live product uses `shinrai-genius` |
| `ops/ws-qwen9b-{vision,models-stage}.sh` | delete | retired document/VLM lane; OvisOCR2 and `shinrai-genius` replace it |
| Qwopus/Qwen modes in `ops/ws-llm-switch.sh` | delete | could accidentally restore retired services |
| `output/`, `.playwright-cli/`, caches, `node_modules/` | generated | local artifacts; not source and not part of cleanup commits |
| vendor names in lockfiles/licenses/build adapters | keep | legal attribution and reproducible builds |
| vendor names in Factory edition visible copy | delete | violates product branding contract |

## Untouched by this cleanup

- Corporate and Education feature/UI implementation owned by the intern team.
- Existing user deletion of `CLAUDE.md`.
- Dirty state inside the pinned `projects/Factory` submodule.
- Live databases, model weights, Docker volumes, mail credentials, and source
  evidence.

## Removal rule

Source launchers deleted here remain recoverable from Git. Runtime data is not
deleted. Any future data or volume cleanup requires backup, archive, restore
verification, and live health proof before removal.

## Verification record

- Ownership and project-layout guards: pass.
- Core auth boundary: 28/28 pass, including dangling symlink, unrelated hex
  digest, and symlinked-checkout-root adversarial cases.
- Operator auth verifier: 6/6 pass.
- Factory deploy/helper Node contracts: 22/22 pass.
- Factory Python: 190/192 in the broad run; the two failures were the same
  concurrent first-constructor SQLite sidecar race. The exact test passed on
  immediate isolated rerun and remains an open flaky reliability finding.
- Bash syntax, ShellCheck, Factory Compose rendering, and diff hygiene: pass.
- Graphify local AST audit: 786 SHINRAI-owned code files, 19,673 nodes, 47,878
  edges. No hook or production dependency installed.
- Live resync exposed stale `socat` listeners on the two fast runtime ports.
  Production runtimes bind `0.0.0.0`, so deploy now creates gateway bridges only
  for explicit loopback-only development.
- Public verification exposed a raw 404/401 for an unauthenticated bookmarked
  Factory document route. Core now redirects that route to the protected Factory
  launcher; API and asset requests remain fail-closed.
