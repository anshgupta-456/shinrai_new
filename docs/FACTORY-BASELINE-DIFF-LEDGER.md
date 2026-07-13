# Factory Open Design baseline diff ledger

Date: 2026-07-13
Issue: [#17](https://github.com/jaishy0x/SHINRAI/issues/17)
Branch: `codex/factory-open-design-baseline-clean`
Exact base: `db268ec29320efb7ed2e71b2e8f8c2ba0393cea5` (`origin/main`)
Read-only reference: `aeafddfc6b9fa086b81b2380f35ca1a0038b0ba8`

This branch was reconstructed path by path. No commit from the reference branch was merged, rebased, or cherry-picked. The ledger classifies all 325 paths in the final base-to-branch diff; the rules are exhaustive and mutually exclusive in the listed order.

The PR #4 baseline content is reproduced with one compatibility correction in its patch: `apps/web/src/i18n/types.ts` reads `NEXT_PUBLIC_SHINRAI_FACTORY_EDITION` locally instead of using the reference's extensionless cross-module import. The behavior is equivalent, while the local constant passes both NodeNext typechecking and the Next.js Turbopack production build.

## Classification summary

| Class | Paths | Ownership rule |
| --- | ---: | --- |
| Factory replacement | 33 | `.gitmodules`, `projects/Factory`, the retired pointer files below that path, and `deploy/factory-open-design/**` |
| Factory legacy retirement and ops | 252 | `products/factory/**`, `projects/shinrai/factory/**`, old Factory-only Core routes/UI/tests/docs/scripts, and the two standalone Factory deploy/backup scripts |
| Justified shared Core hooks | 21 | Exact allow-list in the table below; each hunk removes Factory from the shared Core namespace or redirects its retired routes |
| Justified shared deploy/ops hooks | 10 | Exact allow-list in the table below; each hunk removes the old Factory services/runtime or registers the standalone app, health check, or backup |
| Factory docs/root metadata | 9 | `AGENTS.md`, `STATUS.md`, root/product READMEs, and Factory/product-split architecture documents, including this ledger |

## Factory-owned path rules

| Rule | Classification and reason |
| --- | --- |
| `.gitmodules`, `projects/Factory`, `projects/Factory/**` | Replace the legacy five-surface pointer tree with the pinned `nexu-io/open-design` gitlink. |
| `deploy/factory-open-design/**` | PR #4 baseline runtime, edge, patch, edition skills, and focused tests. The directory has no mail intake, provider adapter, catalog, routing, promotion, or GBrain queue additions from PR #5/#6. |
| `products/factory/**`, `projects/shinrai/factory/**`, `projects/shinrai/docs/MANUFACTURING-PLAN.md` | Retire the superseded in-Core Factory implementation and its historical manufacturing plan. |
| `ops/browser-1per-tier-verify.mjs`, `ops/browser-factory-tier-verify.mjs`, old `ops/ws-factory-*`, `ops/ws-gpu-{ernie,genie,mesh}-window.sh`, `ops/ws-run-ernie-benchmark.sh`, `ops/ws-verify-factory-agent.sh` | Retire scripts coupled only to the removed Factory API/CAD/vision/model-pool stack. The two new `ws-factory-open-design-*` scripts are classified under the standalone baseline. |
| `projects/shinrai/BE/src/lib/{factoryCaseSchema,factoryCases,quoteDraft}.ts`, `projects/shinrai/BE/src/routes/{drawings,factory,factoryCases,quotes}.ts`, and their Factory-only tests | Retire the old Factory API and SQL-plane implementation from Core. `BE/tests/unit/nsDb.test.mts` is deleted because it exclusively tests the removed dual Core/Factory DB-plane adapter. |
| `projects/shinrai/frontend/public/factory/**`, Factory cases/drawings/quotes/sketch pages, `src/components/factory/**`, `src/lib/{factoryIr,factoryPipeline,factoryWorkflow}.ts`, and `factoryIr.test.mts` | Retire only the old Factory UI/data path. Shared Copilot, shell, layout, and styling files remain byte-identical to the base. |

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
| `projects/shinrai/BE/src/lib/product.ts` | Make the shared Core product type and allow-list exactly Corporate/Education. |
| `projects/shinrai/BE/src/lib/tenancy.ts` | Remove the unreachable Factory tenant prefix branch. |
| `projects/shinrai/BE/src/routes/auth.ts` | Correct the switch-product comment after Factory leaves Core; no auth behavior changes beyond the canonical product allow-list. |
| `projects/shinrai/BE/src/routes/internalRead.ts` | Reject retired Factory headers on the internal read channel. |
| `projects/shinrai/BE/src/routes/oauth.ts` | Reject retired Factory OAuth state on the shared Core callback. |
| `projects/shinrai/BE/tests/unit/shinraiDb.test.mts` | Update the demo-membership assertion from three products to the two remaining Core products. |
| `projects/shinrai/frontend/next.config.ts` | Add temporary redirects from `/factory` and `/factory/:path*` to the standalone Factory origin; no shared headers, rewrites, or styling change. |
| `projects/shinrai/frontend/src/app/api/dev-login/route.ts` | Remove the Factory dev tenant and fail closed for any product outside Corporate/Education. |
| `projects/shinrai/frontend/src/app/login/page.tsx` | Remove the Factory selector/dev tenant and normalize a stale persisted Factory preference to Corporate so the Core login remains usable. |
| `projects/shinrai/frontend/src/lib/product-routes.ts` | Remove Factory slug/route ownership from the shared Core router while preserving Corporate/Education route rules. |
| `projects/shinrai/frontend/tests/unit/product_routes.test.mts` | Preserve the Core route suite, remove obsolete Factory expectations, and assert Factory slugs/paths fail closed. |

## Shared deploy and ops hook allow-list

| Path | Hunk-level justification |
| --- | --- |
| `deploy/product/cloudflared-config.yml` | Register `factory.shristyverse.com` to the standalone auth proxy on the existing shared network. |
| `deploy/product/docker-compose.yml` | Remove only old Factory volumes, GBrain, API/render/compile services, Core BE Factory env/runtime wiring, and dependencies; Corporate/Education services and model URLs are unchanged. |
| `ops/campus-doctor.sh` | Replace six old Factory API/renderer/compiler/ingest/OCR checks with standalone app, proxy, and backup-integrity checks. |
| `ops/systemd/shinrai-runtimes.service` | Remove Factory `:8805` from the Core runtime service description; executable behavior remains delegated to `ws-runtime-resync.sh`. |
| `ops/verify-project-layout.sh` | Verify Corporate/Education pointer surfaces unchanged, verify the Factory gitlink/Open Design origin and reset assets, and reject surviving legacy Factory paths. |
| `ops/ws-bootstrap.sh` | Register the standalone backup as `ExecStartPre` and mirror the doctor check replacement; all other bootstrap behavior is unchanged. |
| `ops/ws-genius-product-verify.sh` | Remove only Factory sidecar/env/`:8805` probes from the Core genius verification. |
| `ops/ws-product-deploy.sh` | Remove old Factory VLM bridges and 12B vision startup from the Core product deploy path; ASR/OCR/Core deployment remains unchanged. |
| `ops/ws-runtime-bind-all-fix.sh` | Remove the retired Factory `:8805` runtime/bridge from the repair loop. |
| `ops/ws-runtime-resync.sh` | Remove Factory runtime home, launch, auth probe, and bridge; preserve both Core and fast-lane runtimes. |

## Scope exclusions and proof targets

The following forbidden surfaces are required to remain byte-identical to the exact base: `projects/Corporate/**`, `projects/Education/**`, root/Core package manifests and lockfiles, shared global layout and styles, and shared Copilot/chat/ingest/OCR/Brain/ASR/Voicebox implementation. The final verification records zero-diff checks for these paths and rejects any path not matched by this ledger.

Deployment, production data migration, Hubble integration, merge, and PR #4 changes are intentionally outside this branch. The strict parent Guru/PM owns those release-train steps.
