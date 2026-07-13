# Factory Open Design baseline diff ledger

Date: 2026-07-13
Issue: [#17](https://github.com/jaishy0x/SHINRAI/issues/17)
Branch: `codex/factory-open-design-baseline-clean`
Exact base: `db268ec29320efb7ed2e71b2e8f8c2ba0393cea5` (`origin/main`)
Read-only reference: `aeafddfc6b9fa086b81b2380f35ca1a0038b0ba8`

This branch was reconstructed path by path. No commit from the reference branch was merged, rebased, or cherry-picked. The ledger classifies all 361 paths in the final base-to-branch diff; the rules are exhaustive and mutually exclusive in the listed order.

The PR #4 baseline content is reproduced with two bounded corrections. First, `apps/web/src/i18n/types.ts` reads `NEXT_PUBLIC_SHINRAI_FACTORY_EDITION` locally instead of using the reference's extensionless cross-module import; the behavior is equivalent, while the local constant passes both NodeNext typechecking and the Next.js Turbopack production build. Second, issue [#22](https://github.com/jaishy0x/SHINRAI/issues/22) invalidated PR #4's same-UID review signer: this baseline removes the signer/key/decision-persistence path and the 3D concept workflow instead of reproducing a forgeable authorization claim.

## Classification summary

| Class | Paths | Ownership rule |
| --- | ---: | --- |
| Factory replacement | 33 | `.gitmodules`, `projects/Factory`, the retired pointer files below that path, and the final `deploy/factory-open-design/**` baseline without the removed 3D skill |
| Factory legacy retirement and ops | 258 | `products/factory/**`, `projects/shinrai/factory/**`, old Factory-only Core routes/UI/tests/docs/scripts, five newly identified orphan Factory helpers/tests, and the two standalone Factory deploy/backup scripts |
| Justified shared Core hooks | 52 | Exact allow-list in the table below; each hunk removes Factory from shared Core or runtime-validates the remaining two-product state |
| Justified shared deploy/ops hooks | 10 | Exact allow-list in the table below; each hunk removes the old Factory services/runtime or registers the standalone app, health check, or backup |
| Factory docs/root metadata | 8 | `AGENTS.md`, `STATUS.md`, root `README.md`, and Factory/product-split architecture documents, including this ledger |

## Factory-owned path rules

| Rule | Classification and reason |
| --- | --- |
| `.gitmodules`, `projects/Factory`, `projects/Factory/**` | Replace the legacy five-surface pointer tree with the pinned `nexu-io/open-design` gitlink. |
| `deploy/factory-open-design/**` | PR #4 baseline runtime, edge, patch, three edition skills, and focused tests, corrected to fail closed for issue #22. The directory has no 3D concept skill, review signing key, confirmation mint/persistence path, mail intake, provider adapter, catalog, routing, promotion, or GBrain queue additions from PR #5/#6. |
| `products/factory/**`, `projects/shinrai/factory/**`, `projects/shinrai/docs/MANUFACTURING-PLAN.md` | Retire the superseded in-Core Factory implementation and its historical manufacturing plan. |
| `ops/browser-1per-tier-verify.mjs`, `ops/browser-factory-tier-verify.mjs`, old `ops/ws-factory-*`, `ops/ws-gpu-{ernie,genie,mesh}-window.sh`, `ops/ws-run-ernie-benchmark.sh`, `ops/ws-verify-factory-agent.sh` | Retire scripts coupled only to the removed Factory API/CAD/vision/model-pool stack. The two new `ws-factory-open-design-*` scripts are classified under the standalone baseline. |
| `projects/shinrai/BE/src/lib/{drawingAttachments,drawingEmailHook,factoryCaseSchema,factoryCases,quoteDraft}.ts`, `projects/shinrai/BE/src/routes/{drawings,factory,factoryCases,quotes}.ts`, and their Factory-only tests | Retire the old Factory API and SQL-plane implementation from Core. The drawing helpers and tests had no non-Factory callsite. `BE/tests/unit/nsDb.test.mts` exclusively tested the removed dual Core/Factory DB-plane adapter. |
| `projects/shinrai/frontend/public/factory/**`, Factory cases/drawings/quotes/sketch pages, `src/components/factory/**`, `src/lib/{factoryIr,factoryPipeline,factoryWorkflow,sketchCopilot}.ts`, and `factoryIr.test.mts` | Retire the old Factory UI/data path. Shared files changed only where the exact allow-list below removes a Factory branch, string, prop, or style selector. |

## Issue #22 fail-closed correction

PR #4's review HMAC key lived under `/app/.od` and was readable by the same Unix identity and filesystem-traversing shell runtime as the agent. The signature covered review data but did not bind the complete source/evidence identity. Prompt instructions therefore could not make the resulting confirmation a human authorization boundary.

The clean baseline has no review signing key loader, explicit-confirmation parser, confirmation mint/persistence record, 3D concept skill/catalogue entry, or 3D UI tab/button. Drawing review, Design workspace, and Engineering review remain active. Their outputs are editable, evidence-linked, and non-manufacturing; stale browser state outside `pending`, `revised`, or `rejected` is discarded. Issue #22 must supply an isolated human-approval signer and complete evidence binding before any downstream concept workflow can return.

## PR #21 blocking-finding remediation

This follow-up makes the three bundled `shinrai-*` skills immutable Factory edition assets. The patched daemon resolves the exact bundled files before any `/app/.od` user entry, and all static-resource create, update, install, and delete routes reject those reserved identifiers before authentication/origin handling. This keeps a loopback request without an `Origin` header from bypassing the immutable-resource boundary. The focused daemon regression creates a malicious user-side `shinrai-factory-orchestrator` shadow containing `retired-3D`, proves normal user resolution can see it, and then proves the Factory resolver and details API expose only the bundled content and SHA-256.

The Factory deploy script now inspects the live container API and fails closed unless every active reserved skill reports `source: built-in`, the expected content SHA-256, and byte-for-byte bundled content. It no longer treats a sorted ID list as sufficient attestation. The strict patch replay check uses `--unidiff-zero --recount --whitespace=error-all`; the pinned `projects/Factory` gitlink remains at its clean baseline commit.

Core product identity is additionally fail-closed: a present JWT `prd` must be exactly `corporate` or `education`; a legacy JWT with no `prd` remains intentionally accepted and defaults through the established Corporate behavior. Middleware returns before `next()` for every invalid present claim, switch-product therefore cannot mutate or mint from an invalid origin, and login/signup validate supplied body and `X-Shinrai-Product` values for validity and equality before credentials or database writes. Membership and account-namespace reads filter raw invalid SQLite product rows without mutation, so repeated reads are idempotent and valid rows remain visible.

## Shared Core hook allow-list

| Path | Hunk-level justification |
| --- | --- |
| `projects/shinrai/BE/src/app.ts` | Remove imports and `/agent` mounts for the four deleted Factory routers. |
| `projects/shinrai/BE/src/db/shinraiDb.ts` | Remove Factory schema/plane construction, Factory namespace acceptance, Factory demo membership, and the Factory singleton; preserve the Core schema and Corporate/Education behavior. |
| `projects/shinrai/BE/src/lib/blobStore.ts` | Reject the retired `factory` Core product before selecting the remaining Core blob root. |
| `projects/shinrai/BE/src/lib/dbPaths.ts` | Remove the Factory SQLite path and collapse blob-root selection to the unchanged Core database directory. |
| `projects/shinrai/BE/src/lib/emailExecutors.ts` | Replace the obsolete three-product local union with the now two-value canonical `Product` type; executor behavior is otherwise unchanged. |
| `projects/shinrai/BE/src/lib/gbrainClient.ts` | Remove Factory GBrain URL selection; retain the shared Core GBrain URL. |
| `projects/shinrai/BE/src/lib/google/sync.ts` | Remove Factory drawing-label scanning/logging while leaving Gmail thread/message persistence unchanged. |
| `projects/shinrai/BE/src/lib/googleExecutors.ts` | Reject the retired `factory` product in approval payload validation. |
| `projects/shinrai/BE/src/lib/nsDb.ts` | Remove Factory DB dispatch, Factory namespace enumeration, and the dual-plane test helper; retain Core namespace access. |
| `projects/shinrai/BE/src/lib/pageAgentPlan.ts` | Restrict same-app navigation guidance to `/corporate` and `/education`. |
| `projects/shinrai/BE/src/lib/pixelragDoc.ts` | Remove the stale CAD/RFQ purpose from the shared document prompt; preserve page-faithful grounded extraction behavior. |
| `projects/shinrai/BE/src/lib/product.ts` | Make the shared Core product type and allow-list exactly Corporate/Education. |
| `projects/shinrai/BE/src/lib/qwen9bDoc.ts` | Remove the stale CAD/RFQ purpose from the Qwen document prompt; preserve grounded Markdown conversion. |
| `projects/shinrai/BE/src/lib/tenancy.ts` | Remove the unreachable Factory tenant prefix branch. |
| `projects/shinrai/BE/src/routes/auth.ts` | Runtime-validate login and signup body products before authentication or writes, so retired/arbitrary values cannot resolve stale memberships or mint a Core JWT. |
| `projects/shinrai/BE/src/middleware/auth.ts` | Reject every present non-Core JWT product claim before calling downstream middleware. Missing legacy product claims retain the pre-existing Corporate compatibility behavior. |
| `projects/shinrai/BE/tests/unit/auth.test.mts` | Prove invalid string, array, null, and object JWT product claims return `401` and never call `next`; prove legacy missing claims remain accepted. |
| `projects/shinrai/BE/tests/unit/routes_auth_product_validation.test.mts` | Prove retired/arbitrary login, signup, and switch requests return `400 invalid_product` without JWTs, user creation, or membership mutation, including invalid/mismatched/duplicate body-header products before credential verification and invalid-origin JWT claims. |
| `projects/shinrai/BE/src/routes/internalRead.ts` | Reject retired Factory headers on the internal read channel. |
| `projects/shinrai/BE/src/routes/oauth.ts` | Reject retired Factory OAuth state on the shared Core callback. |
| `projects/shinrai/BE/tests/unit/consistency.test.mts` | Rename a local response-factory variable so the scope guard can reserve `factory` exclusively for intentional standalone references; test behavior is unchanged. |
| `projects/shinrai/BE/tests/unit/shinraiDb.test.mts` | Update the demo-membership assertion from three products to the two remaining Core products, prove membership persistence rejects runtime-bypassed retired/arbitrary products, and prove raw invalid membership/Google/IMAP rows are omitted while valid rows are preserved idempotently. |
| `projects/shinrai/frontend/next.config.ts` | Add temporary redirects from `/factory` and `/factory/:path*` to the standalone Factory origin; no shared headers, rewrites, or styling change. |
| `projects/shinrai/frontend/src/app/(shell)/[product]/approvals/page.tsx` | Remove the Factory compact/hidden-panel branches; retain the Corporate/Education approvals layout. |
| `projects/shinrai/frontend/src/app/(shell)/[product]/assistant/page.tsx` | Remove Factory assistant copy, command-center branches, and hero exceptions; retain both Core assistants. |
| `projects/shinrai/frontend/src/app/(shell)/[product]/brain/page.tsx` | Remove Factory-specific prompts and minimal mode; retain Corporate/Education Brain behavior. |
| `projects/shinrai/frontend/src/app/(shell)/[product]/email/page.tsx` | Restrict the shared email page to Corporate and remove Factory compact-mode branches. |
| `projects/shinrai/frontend/src/app/(shell)/[product]/files/page.tsx` | Remove Factory case linkage, status copy, and dock variants; retain Corporate/Education files behavior. |
| `projects/shinrai/frontend/src/app/(shell)/[product]/layout.tsx` | Correct the product-boundary comment to the two valid Core URL namespaces; runtime behavior is unchanged. |
| `projects/shinrai/frontend/src/app/(shell)/[product]/settings/page.tsx` | Remove Factory integration, connector, badge, and workspace branches; retain Corporate/Education settings. |
| `projects/shinrai/frontend/src/app/api/dev-login/route.ts` | Remove the Factory dev tenant and fail closed for any product outside Corporate/Education. |
| `projects/shinrai/frontend/src/app/globals.css` | Delete only selectors owned by the retired Factory pages/components; shared Corporate/Education rules remain. |
| `projects/shinrai/frontend/src/app/login/page.tsx` | Remove the Factory selector/dev tenant and runtime-validate login/dev-login responses against the requested Core product and identity. Invalid persisted preferences are discarded by `app-context`, not mapped to Corporate. |
| `projects/shinrai/frontend/src/components/brain/BrainSearch.tsx` | Remove the Factory-only minimal presentation prop and branches. |
| `projects/shinrai/frontend/src/components/dock/ShellAssistantDock.tsx` | Remove Factory sketch context, suggestions, and copy from the shared assistant dock. |
| `projects/shinrai/frontend/src/components/email/EmailShell.tsx` | Remove Factory case navigation and Factory-specific inbox behavior. |
| `projects/shinrai/frontend/src/components/files/FilesView.tsx` | Remove the Factory case identifier/folder branch and its UI copy. |
| `projects/shinrai/frontend/src/components/pageAgent/PageAgentBar.tsx` | Remove Factory route/page labels from the page-agent context. |
| `projects/shinrai/frontend/src/components/shell/AppChrome.tsx` | Remove Factory navigation, route ownership, switch targets, and product branches from shared chrome. |
| `projects/shinrai/frontend/src/components/shell/GlobalSearch.tsx` | Remove Factory cases/sketch result kinds and destinations from shared search. |
| `projects/shinrai/frontend/src/components/shell/ProfileMenu.tsx` | Limit switching to Corporate/Education, validate the backend response, and leave session/route unchanged on failure. |
| `projects/shinrai/frontend/src/components/ui/NavIcons.tsx` | Remove icons used only by retired Factory routes. |
| `projects/shinrai/frontend/src/components/ui/PageHeader.tsx` | Remove the compact variant that existed only for in-Core Factory pages. |
| `projects/shinrai/frontend/src/lib/app-context.tsx` | Runtime-validate persisted session/preferences and every state write; delete malformed or stale Factory values instead of coercing them to Corporate. |
| `projects/shinrai/frontend/src/lib/assistantSuggestions.ts` | Remove Factory starter prompts and throw for arbitrary runtime products instead of falling through to Corporate. |
| `projects/shinrai/frontend/src/lib/coreClient.ts` | Remove retired Factory CAD/RFQ APIs and runtime-validate switch responses before exposing them to UI state. |
| `projects/shinrai/frontend/src/lib/dockContextBanner.ts` | Remove Factory pages and context labels from the shared dock banner. |
| `projects/shinrai/frontend/src/lib/i18n.ts` | Define `Product` exactly as `corporate | education` and remove retired Factory/CAD/mesh/RFQ/files/Brain/approval strings in both locales. |
| `projects/shinrai/frontend/src/lib/product-routes.ts` | Remove Factory slug/route ownership from the shared Core router while preserving Corporate/Education route rules. |
| `projects/shinrai/frontend/src/lib/productState.ts` | Add pure validators for persisted session/preferences and auth/switch payloads; only complete Corporate/Education values pass. |
| `projects/shinrai/frontend/tests/unit/assistantSuggestions.test.mts` | Replace arbitrary-to-Corporate fallback assertions with fail-closed runtime-product assertions. |
| `projects/shinrai/frontend/tests/unit/core_product_scope.test.mts` | Scan shared FE/BE source and fail on reintroduced Factory product branches/helpers; separately require the intentional external redirect. |
| `projects/shinrai/frontend/tests/unit/product_routes.test.mts` | Preserve the Core route suite, remove obsolete Factory expectations, and assert Factory slugs/paths fail closed. |
| `projects/shinrai/frontend/tests/unit/product_state.test.mts` | Cover valid two-product state and rejection of stale Factory/arbitrary persisted and backend payloads. |

## Shared deploy and ops hook allow-list

| Path | Hunk-level justification |
| --- | --- |
| `deploy/product/cloudflared-config.yml` | Register `factory.shristyverse.com` to the standalone auth proxy on the existing shared network. |
| `deploy/product/docker-compose.yml` | Remove only old Factory volumes, GBrain, API/render/compile services, Core BE Factory env/runtime wiring, and dependencies; Corporate/Education services and model URLs are unchanged. |
| `ops/campus-doctor.sh` | Replace six old Factory API/renderer/compiler/ingest/OCR checks with standalone app, proxy, and backup-integrity checks. |
| `ops/systemd/shinrai-runtimes.service` | Remove Factory `:8805` from the Core runtime service description; executable behavior remains delegated to `ws-runtime-resync.sh`. |
| `ops/verify-project-layout.sh` | Verify Corporate/Education pointer surfaces unchanged, verify the Factory gitlink/Open Design origin and reset assets, and reject surviving legacy Factory paths. |
| `ops/ws-factory-open-design-deploy.sh` | Fail closed during deploy attestation unless the live Factory API reports each reserved skill's built-in source, deterministic bundled SHA-256, and exact bundled content. |
| `ops/ws-bootstrap.sh` | Register the standalone backup as `ExecStartPre` and mirror the doctor check replacement; all other bootstrap behavior is unchanged. |
| `ops/ws-genius-product-verify.sh` | Remove only Factory sidecar/env/`:8805` probes from the Core genius verification. |
| `ops/ws-product-deploy.sh` | Remove old Factory VLM bridges and 12B vision startup from the Core product deploy path; ASR/OCR/Core deployment remains unchanged. |
| `ops/ws-runtime-bind-all-fix.sh` | Remove the retired Factory `:8805` runtime/bridge from the repair loop. |
| `ops/ws-runtime-resync.sh` | Remove Factory runtime home, launch, auth probe, and bridge; preserve both Core and fast-lane runtimes. |

## Scope exclusions and proof targets

The following forbidden surfaces are required to remain byte-identical to the exact base: `projects/Corporate/**`, `projects/Education/**`, root/Core package manifests and lockfiles, and shared generic Copilot/chat/ingest/OCR/Brain/ASR/Voicebox implementation. Shared layout/components/styles differ only at the exact paths above, where a Factory product branch, prop, string, route, or selector is removed. The final verification records zero-diff checks for the forbidden paths and rejects any path not matched by this ledger.

Deployment, production data migration, Hubble integration, merge, and PR #4 changes are intentionally outside this branch. The strict parent Guru/PM owns those release-train steps.
