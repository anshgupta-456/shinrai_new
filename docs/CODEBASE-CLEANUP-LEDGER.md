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

- The post-release source candidate removes the OpenCode executable,
  configuration, model catalogue, and fallback surface. Factory now admits
  only source-pinned Grok Build over ACP and rejects direct requests for other
  agent identifiers. This Grok-only delta is source-verified and is not yet
  deployed; the deployment evidence below describes the preceding candidate.
- 2026-07-16 release candidate `93e0fdd1` is deployed on the WS and synchronized
  to GitHub and Forgejo on `codex/factory-project-workflow-hardening`; it is not
  merged to `main`.
- Factory deployment/helper Node contracts: 32/32 pass.
- The full Factory Python deployment gate passed before the WS image replacement.
- The preceding deployed Factory container used a disabled remote-catalogue
  fallback and bundled `/usr/bin/rg`; the current source removes that fallback
  entirely while retaining bundled ripgrep.
- In-app-browser proof covers Factory corpus → genius → evidence-bound CAD and
  a persisted Gmail-document CAD record. Both outputs are explicitly
  non-manufacturing and export remains blocked.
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
