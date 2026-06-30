# Backend

Owns Core BE, product policy, auth, moat verification, approval execution,
sync/connectors, audit, and shared protocol contracts.

## Current Entry Points

- `core-be` -> `projects/shinrai/BE`
- `moat` -> `projects/shinrai/moat`
- `events` -> `projects/shinrai/events`

## Responsibilities

- Core remains the policy wall between user clients and the AI appliance.
- Approval tokens are verified byte-intact and never re-signed.
- Product and tenant separation is enforced outside model prompts.
- Mutating actions land only through the HMAC approval gate.

## Required Proof

- `npm run typecheck` in `projects/shinrai/BE`.
- Targeted BE unit/smoke tests for changed surfaces.
- Moat and separation tests for any auth, product, memory, or approval change.
