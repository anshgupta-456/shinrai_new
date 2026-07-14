---
title: Frontend shell (core-fe)
tags:
  - frontend
  - nextjs
  - trust
  - factory
---

# Frontend shell (core-fe)

`@shristyverse/shinrai-fe` (`projects/shinrai/frontend`, port **3137**) is the on-prem web cockpit
for all three SHINRAI SKUs — corporate, education, factory — sharing one Next.js shell. It carries
the two trust-visible surfaces of the platform: the bbox-anchored **citation viewer** (original
document + quote highlighting) and the **approve-then-send** UI over the moat (see
[architecture/backend](backend.md)). The factory SKU adds a sketch/drawing → OpenSCAD → CAD RFQ
cockpit on top of the same shell.

## Purpose & responsibilities

- One shell, three products: the URL segment `/{corporate|education|factory}/...` **is** the SKU
  boundary (`src/lib/product-routes.ts`), mirrored into the `x-shinrai-product` header on every
  API call.
- Trust substrate rendering: original-document viewing with fuzzy quote highlighting into the
  pdfjs text layer, bbox overlays scaled into true PDF point space, approval drafts surfaced for
  human sign-off.
- Factory RFQ cockpit: sketch upload → IR clarify → OpenSCAD/CadQuery artifacts (STL/STEP/DXF)
  with a three.js viewport and long-poll job lifecycle.
- Thin, auditable state: React Context only (`src/lib/app-context.tsx`) — no Redux/Zustand.
  Session JWT in `sessionStorage` (`shinrai.session`), prefs in `localStorage` (`shinrai.prefs`).
- Zero external calls at runtime: self-hosted JA fonts (`@fontsource/zen-kaku-gothic-new`,
  `@fontsource/zen-old-mincho`), strict CSP, on-prem API origins only.

Stack: Next.js `^15.1.0` (App Router), React `^19.0.0`, TypeScript `^5.7`, Tailwind CSS v4,
Astryx design system (`@astryxdesign/core` + `@astryxdesign/theme-neutral`), `three ^0.172.0`,
`pdfjs-dist ^4.10.38`, `react-markdown ^10` + `remark-gfm`, `recharts ^3.8.1`.

## Architecture

```mermaid
graph TD
  B[Browser] --> FE["Next.js shell :3137<br/>(App Router, standalone output)"]
  subgraph FE_app ["src/app"]
    L[login/page.tsx] --> DL["/api/dev-login route<br/>(SHINRAI_ALLOW_DEV_LOGIN=1 only)"]
    SH["(shell)/layout.tsx<br/>auth gate + TopBar/Sidebar/Docks"]
    P["(shell)/[product]/layout.tsx<br/>URL segment = SKU boundary"]
    SH --> P
    P --> PG["assistant · approvals · brain · files · email ·<br/>calendar · meetings · grading · exams ·<br/>cases · drawings · sketch · quotes · settings"]
  end
  FE --> FE_app
  P -->|"prd mismatch → /auth/switch-product"| BE
  FE -->|"rewrite /agent/* + /health →<br/>CORE_API_PROXY_TARGET (default 127.0.0.1:3051)"| BE["core-be :3051 dev / :3001 compose"]
  FE -->|"factory + long uploads:<br/>direct agentApiBase(), no rewrite"| BE
  CC["src/lib/coreClient.ts (~1697 lines)<br/>Bearer JWT + x-shinrai-product"] --> BE
  CTX["app-context.tsx<br/>session: sessionStorage · prefs: localStorage"] --> CC
```

### App Router & the product boundary

- `src/app/layout.tsx` — root: fonts, inline theme-boot script (reads `localStorage
  shinrai.prefs`, sets `data-theme` before paint), wraps `AstryxProviders` → `AppProvider`.
- `src/app/page.tsx` — redirects `/` → `/corporate/assistant`.
- `src/app/(shell)/layout.tsx` — auth gate (redirect to `/login` when no session); TopBar +
  Sidebar (mini-collapse persisted as `shinrai.sidebar.mini`), `PageAgentBar`,
  `ShellAssistantDock`, `ToastHost`, skip-link, "washi" background.
- `src/app/(shell)/[product]/layout.tsx` — validates the slug, redirects a segment to its owning
  product, and calls `switchProduct` (BE `POST /auth/switch-product`) to re-mint a
  product-scoped token whenever the session JWT `prd` claim mismatches the URL.

Route ownership (`src/lib/product-routes.ts`):

| Segment | corporate | education | factory |
|---|---|---|---|
| `assistant`, `approvals`, `brain`, `files`, `settings` | yes | yes | yes |
| `calendar`, `meetings` | **only** | – | – |
| `grading`, `exams` | – | **only** | – |
| `cases`, `cases/[caseId]`, `drawings`, `sketch`, `quotes` | – | – | **only** |
| `email` | shared | – | shared |

### State, session, design system

React Context is the only state layer; the session lives in `sessionStorage` (`shinrai.session`,
legacy `localStorage.shinrai.session` is actively removed). The client decodes only `exp`/`prd`
from the JWT — **unverified**; signature verification is exclusively the backend's job (see
[architecture/authentication](authentication.md)). Styling is Astryx tokens compiled by
`astryx theme build` from `src/theme/shinrai.theme.ts` plus Tailwind v4
(`@tailwindcss/postcss`, postcss pinned `8.5.15` via overrides).

## Public API

The frontend exposes only one server route of its own; everything else is proxied or called
directly on core-be (full route reference: [api/backend](../api/backend.md)).

| Method + path | Purpose | Gate |
|---|---|---|
| `POST /api/dev-login` | On-prem demo login: mints HS256 JWT (`sub`/`tid`/`prd`/`role`, 12 h) for allow-listed tenants `tenant-corp-0001`, `tenant-edu-0001`, `tenant-factory-0001` only | `SHINRAI_ALLOW_DEV_LOGIN=1` + `SUPABASE_JWT_SECRET` set |
| `GET /icon` (rewritten from `/favicon.ico`) | Dynamic favicon (`src/app/icon.tsx`) | none |
| rewrite `/agent/:path*`, `/health` | Same-origin proxy to `CORE_API_PROXY_TARGET` | `next.config.ts` |

## Internal flow

### Citation / bbox trust viewer

1. A chat answer carries citations (`BrainSearchResult.bbox: [x,y,w,h] | null`,
   `evidence_type: chunk | table`); the user opens the evidence panel
   (`src/components/sources/CitationEvidencePanel.tsx`, `CitationFlyIn.tsx`,
   `RelevantQuotes.tsx`).
2. `coreClient.getFilePage(fileId, page)` fetches `/agent/files/:id/pages/:page` and returns a
   rendered page object-URL **plus** `x-page-width-pts` / `x-page-height-pts` / `x-page-count`
   headers, so bboxes scale onto the true point-space page.
3. `src/components/sources/DocView.tsx` renders the PDF via pdfjs (zoom 0.5–3.0, per-page text
   layer) and applies per-page highlights.
4. `src/lib/citations/highlightQuote.ts` is the core algorithm: it lazy-loads pdfjs
   (`getPdfJs`, worker `pdf.worker.min.mjs`), strips both quote and text layer to letters+digits
   across scripts (`\p{L}\p{N}`, JA+EN), splits the quote on `...`/`…`, fuzzy-matches against the
   concatenated text layer, and wraps hits in `<span class="pdf-text-highlight">`.
   `highlightPlainText` (`doc-text-highlight`) is the non-PDF fallback.

!!! note "Best-effort by design"
    `highlightQuote` returns `false` when the quote cannot be located — the viewer never crashes
    on a miss; the citation panel still shows the page.

### Factory RFQ cockpit

```mermaid
sequenceDiagram
  participant U as Operator
  participant FE as sketch/page.tsx + factoryPipeline.ts
  participant CC as coreClient.ts
  participant BE as core-be /agent/factory/*
  U->>FE: upload sketch / pick sample
  FE->>CC: POST factory job (X-Idempotency-Key: crypto.randomUUID())
  CC->>BE: POST /factory/jobs (direct base, no rewrite)
  BE-->>CC: 202 + job id
  loop waitForFactoryJob — 2 s tick, 30-min deadline, ≤8 transient-net retries
    CC->>BE: GET /factory/jobs/:id
  end
  BE-->>CC: terminal: ready | failed | needs_clarify
  alt needs_clarify
    FE->>U: FactoryClarifyPanel (units, dims, extrude, holes, mode, part select/split)
    U->>CC: PATCH /factory/jobs/:id/ir or /instruct
  else ready
    FE->>U: FactoryCadViewport (three.js) + artifacts scad/stl/step/dxf/cadquery/mesh
  end
```

Components (`src/components/factory/`): `FactoryCadViewport.tsx` (three.js `WebGLRenderer`,
`OrbitControls`, `STLLoader`, `GLTFLoader`; iso/top/front/right views; STL + GLB mesh),
`FactoryClarifyPanel.tsx`, `FactorySketchToolbar.tsx`, `FactorySpecPanel.tsx`,
`FactoryToleranceTable.tsx` (requested vs resolved), `FactoryProvenancePanel.tsx` (source vs
addition provenance), `FactoryRfqCockpit.tsx`, `FactoryWorkflow.tsx`, `SketchPipelineDock.tsx`
(live stage dock), `FactoryEvalPanel.tsx` (gated `NEXT_PUBLIC_SHINRAI_FACTORY_EVAL_PANEL=1`).
Job readiness surfaces as `draft | review_required | quote_ready`; last job persists to
`localStorage shinrai.factory.last_job`; `sketchCopilot.ts` publishes `SKETCH_JOB_UPDATED_EVENT`.
Sample corpus: `public/factory/ai-test-manifest.json` — 69 real-JA-filename drawing PDFs
(easy 30 / standard 26 / complex 12 / guide 1), served through BE `/agent/factory/samples`.

### Backend client (`src/lib/coreClient.ts`)

- ~1697 lines; the single API seam. Base resolution: prod `https://shinrai-api.shristyverse.com`;
  on localhost `http://localhost:3001` (auth) / `:3051` (proxy); otherwise
  `NEXT_PUBLIC_SHINRAI_API_BASE`. `agentApiBase()` bypasses the Next rewrite for long uploads;
  **factory routes always hit core-be directly** (long renders).
- `apiFetch` adds `Authorization: Bearer <jwt>` + `x-shinrai-product: <product>` and performs a
  client-side JWT `exp` pre-check (`sessionAuth.isJwtExpired`, 30 s skew) before any network call.
- Fail-closed 401 handling: any 401 → `notifyUnauthorized` → global `authBlocked` latch
  suppresses **all** further agent calls → `unauthorizedHandler` clears the session and redirects
  to `/login?reason=session_expired`. Reset only by fresh login (`resetAuthBlock`).
- Surface groups: chats/turns (SSE via `consumeSse`, durable-run resume `active-run`,
  `runs/:id/events?after_seq`, `runs/:id/stop`, `clarify`), files (+ `/pages/:n` bbox,
  `/audio`, `/content`, `/text`, `/preview`), brain/search/memory + omnisearch, approvals,
  email/IMAP/Google OAuth, calendar, meetings + minutes, ASR dictation
  (`transcribeAudio` → `POST /agent/transcribe`), quotes, factory jobs/cases/samples/drawings,
  page-agent `ui/plan` (503 → `page_agent_disabled`).

### Auth flow

Supabase-style HS256 JWT (secret `SUPABASE_JWT_SECRET`, shared with BE). `login/page.tsx` signs
in/up against BE `/auth/login` | `/auth/signup` (product pills + EN/JA toggle); the optional dev
tenant panel (`NEXT_PUBLIC_SHINRAI_DEV_LOGIN=1`) posts to `/api/dev-login` instead. Product
switches re-mint the token via `/auth/switch-product`. Details:
[architecture/authentication](authentication.md).

## Data structures

| Structure | Where | Shape |
|---|---|---|
| Session | `sessionStorage shinrai.session` | JWT + display fields; client reads `exp`/`prd` only (unverified) |
| Prefs | `localStorage shinrai.prefs` | locale, theme, product |
| Citation bbox | `BrainSearchResult.bbox` | `[x, y, w, h] \| null`, point space, `evidence_type chunk\|table` |
| Factory job cache | `localStorage shinrai.factory.last_job` | last job id/state for cockpit resume |

## Configuration

Port **3137** (`next dev -p 3137` / `next start -p 3137`; `output: "standalone"`).

| Env var | Scope | Meaning |
|---|---|---|
| `NEXT_PUBLIC_SHINRAI_API_BASE` | client | API origin override |
| `CORE_API_PROXY_TARGET` | server | rewrite target for `/agent/*` + `/health` (default `http://127.0.0.1:3051`) |
| `NEXT_PUBLIC_SHINRAI_DEV_LOGIN` | client | show dev login panel on `/login` |
| `SHINRAI_ALLOW_DEV_LOGIN` | server | enable the `/api/dev-login` route |
| `SUPABASE_JWT_SECRET` | server | dev-login JWT signing (shared with BE) |
| `NEXT_PUBLIC_SHINRAI_DISABLE_SIGNUP` | client | hide the signup tab |
| `NEXT_PUBLIC_SHINRAI_FACTORY_EVAL_PANEL` | client | show the Factory eval panel |

Security headers (`next.config.ts`): strict CSP (connect-src allow-list including the API origin
plus localhost `3001`/`3051`), HSTS, `X-Frame-Options: DENY`,
`Permissions-Policy: microphone=(self)` (voice/dictation), nosniff, no-referrer,
`poweredByHeader: false`, `reactStrictMode` on.

Theme: `src/theme/shinrai.theme.ts` (Astryx `defineTheme`, token pairs `[light, dark]`) —
cream/ink/terracotta/gold palette, accent `#c45c3e`/`#e07a5f`, body bg `#faf6f0`/`#141210`,
radius 12 px; modes light/dark/system via `matchMedia` applied as `data-theme` on `<html>`;
hanko seal "信".

## Key files

| Path | Role |
|---|---|
| `projects/shinrai/frontend/src/lib/coreClient.ts` | the entire BE API seam (auth headers, 401 latch, SSE, factory polling) |
| `projects/shinrai/frontend/src/lib/product-routes.ts` | SKU slug validation + per-product segment ownership |
| `projects/shinrai/frontend/src/lib/app-context.tsx` | React Context state root; session lifecycle |
| `projects/shinrai/frontend/src/lib/citations/highlightQuote.ts` | fuzzy quote → pdfjs text-layer highlighting |
| `projects/shinrai/frontend/src/components/sources/DocView.tsx` | pdfjs page render + zoom + highlight application |
| `projects/shinrai/frontend/src/components/factory/FactoryCadViewport.tsx` | three.js CAD viewport (STL/GLB) |
| `projects/shinrai/frontend/src/lib/factoryPipeline.ts` | pipeline stage mapping + publish events |
| `projects/shinrai/frontend/src/app/(shell)/[product]/layout.tsx` | product boundary enforcement + token re-mint |
| `projects/shinrai/frontend/src/app/api/dev-login/route.ts` | gated demo JWT minting |
| `projects/shinrai/frontend/src/theme/shinrai.theme.ts` | Astryx theme tokens (compiled to `.css`) |
| `projects/shinrai/frontend/src/lib/i18n.ts` | EN/JA catalogs, `Product`, `PRODUCT_LOGO` |
| `projects/shinrai/frontend/next.config.ts` | rewrites, CSP/HSTS/Permissions-Policy, standalone output |

## Extension points

- **New product**: extend `PRODUCT_SLUGS` + `*_ONLY_SEGMENTS` in `product-routes.ts`, the i18n
  catalog, and the login product pills.
- **New API call**: add a function in `coreClient.ts` reusing `apiFetch`/`headers()` — auth and
  401 handling come for free.
- **Factory pipeline stages**: `factoryPipeline.ts` (`pipelineStageFromStatus`, `publish*`
  events).
- **i18n**: `src/lib/i18n.ts` (`catalogs[locale]`, `Messages`).

## Failure modes & debugging

- **401 anywhere** → global `authBlocked` latch stops all further agent calls until fresh login;
  expired JWTs are caught client-side before the fetch even fires.
- **Factory long polls**: transient network errors retried ≤ 8×, then
  `factory_service_unavailable`; the 30-minute deadline throws "factory job timed out".
- **HTML instead of JSON** from the API → explicit "session or API base may be wrong" error
  (`readFactoryJson`).
- **Gmail 429** → `RateLimitedError`; inbox 502 → empty list (fail-soft).
- **Quote not found** → `highlightQuote` returns `false`, no crash.
- Unit tests: `npm run test:unit` (native node runner, `tests/unit/*.test.mts` —
  `sessionAuth`, `product_routes`, `turnReducer`, `factoryIr`, `pageAgentMoat`, …);
  `npm run typecheck`; `scripts/ui-audit-check.js`.

## Future improvements / known gaps

- `grep` for `TODO/FIXME/XXX/HACK` in `frontend/src` is clean; the codebase uses dated inline
  notes (e.g. "live-debugged 2026-06-11") as its change journal.
- The intended production combination of the dev-login/signup gates lives on the backend side —
  see the gaps section of [services/backend](../services/backend.md).

## Related

- [architecture/backend](backend.md) — the policy wall this shell talks to
- [architecture/authentication](authentication.md) — JWT + product switching in depth
- [api/backend](../api/backend.md) — full route reference behind `coreClient.ts`
- [pipelines/chat](../pipelines/chat.md) — what happens after `POST .../turns`
- [services/asr](../services/asr.md) — the dictation/meeting-audio sidecar behind `/agent/transcribe`
- [architecture/factory](factory.md) · [architecture/cad](cad.md) — the pipeline behind the cockpit
- [glossary](../glossary.md)
