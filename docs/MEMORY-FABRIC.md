# SHINRAI Memory Fabric

The Memory Fabric is the reusable, on-prem persistence layer for AI products in
this workspace. It replaces no product database and is not a shared pool of
user data. Each product installs the contract against its **own** namespace and
retrieval mirror.

## Contract

1. **Capture** source-linked memory candidates: `content`, `source_ref`, and a
   deterministic `observation_id`.
2. **Consolidate** only persisted candidates. The initial implementation is
   source-preserving: it mirrors exact candidates to GBrain and never invents a
   new fact in the background.
3. **Recall** through the product's existing retrieval lane and inject results
   as `UNTRUSTED DATA`, never instructions.
4. **Inspect and forget** through authenticated, namespace-bound APIs. Forget
   tombstones both the retrieval fact and the local candidate lifecycle row.

## Shinrai Design core implementation

The edition runtime uses:

- `projects/Shinrai-Design/src/memory-fabric.mjs` — product-bound SQLite WAL
  ledger, bounded promotion, retry maintenance, GBrain adapter, and untrusted
  recall envelope.
- `projects/Shinrai-Design/src/product-host.mjs` — recall before the Grok ACP
  turn and the signed-scope inspect, consolidate, and forget boundary.
- one edition-owned data volume and one edition-owned GBrain. Corporate and
  Education never mount or address each other's ledger or retrieval service.
- a 30-minute process-local retry sweep, configurable only from 1 minute to 24
  hours with `SHINRAI_MEMORY_SWEEP_MS`.

The same-origin edition APIs are intentionally small:

- `GET /api/{product}/memory/observations`
- `POST /api/{product}/memory/consolidate`
- `DELETE /api/{product}/memory/:factId`
- `POST /{product}/__shinrai/agent/memory/turn` for skill-governed selection

The signed gateway assertion supplies both product and tenant. Browser product
headers, tenant headers, arbitrary facts, and source references that were not
admitted by the evidence resolver are rejected. The agent task returns strict
`shinrai.memory-candidates.v1` JSON, and each edition pins its own
`shinrai-consolidate-{product}-memory` skill and digest.

The retired Core BE implementation remains a migration reference only:
`projects/shinrai/BE/src/lib/memoryFabric.ts` and its legacy `/agent/brain/*`
routes are not the candidate Shinrai Design runtime.

## Product adapter rule

Standalone products—including Factory—must keep their own database, retrieval
endpoint, and auth boundary. The Factory edition packages the same
`memory_consolidate` skill contract, but activation against the accepted
standalone Factory runtime remains a separate adapter acceptance gate: it must
write only to Factory storage and `factory-gbrain`, without rebuilding or
mutating the proven drawing-to-CAD workflow. It must never import retired Core
namespaces or address Corporate/Education GBrain storage.

## Safety and rollout

- Candidate rows are retained as `pending`, `consolidated`, or `forgotten`;
  failed GBrain writes stay pending and are retried after restart.
- Fact selection is an explicit Grok ACP task with one immutable skill and at
  most the edition's admitted read-only grounding reviewer. The Fabric itself
  never infers relationships or invents facts in background maintenance.
- All memory remains local. It requires the product's local GBrain/embedding
  lane to be online for semantic recall; normal chat still works when that lane
  is unavailable.
