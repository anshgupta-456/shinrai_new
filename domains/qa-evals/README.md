# QA And Evals

Owns route sweeps, eval corpora, browser proof, security checks, and client
acceptance evidence.

## Current Entry Points

- `testdata` -> `projects/shinrai/testdata`
- `ws-full-verify.sh` -> `ops/ws-full-verify.sh`
- `ws-product-smoke.sh` -> `ops/ws-product-smoke.sh`

## Responsibilities

- Separate worked, blocked, partial, and environment-dependent findings.
- Keep Browser proof attached to UI/UX work.
- Keep SOTA model/backend claims behind evals, not preference.

## Required Proof

- Targeted tests for changed code.
- Browser route proof for changed frontend flows.
- Live smoke or explicit blocker for deployment-dependent checks.
