---
title: Frontend Shell (core-fe)
tags:
  - frontend
  - architecture
  - trust
  - factory
---

# Frontend Shell (core-fe)

The on-prem web cockpit for SHINRAI — a single Next.js 15 / React 19 shell serving three product SKUs (`corporate`, `education`, `factory`) over one App Router tree. The URL's first segment **is** the SKU boundary. The shell's trust substrate is original-document citation viewing with quote/bbox highlighting; the Factory SKU adds a sketch/drawing → OpenSCAD/CAD RFQ cockpit. Package: `@shristyverse/shinrai-fe` v0.1.0. Runs on **port 3137**.

## Purpose & responsibilities

- Render the agentic assistant UI (chat, approvals, brain, files) shared by all three products.
- Enforce **route ownership** per SKU: the `[product]` segment gates which pages a product may reach.
- Provide the **TRUST viewer** — render original PDFs via pdfjs and anchor citations as text-layer / bbox highlights so every grounded claim is traceable to source.
- Drive the **Factory CAD cockpit** — three.js viewport, operator clarify panel, and a poll-based RFQ job lifecycle.
- Speak to `core-be` (port 3001) through a single typed client (`coreClient.ts`) that carries `Bearer` + `x-shinrai-product` headers and **fails closed on 401**.
- Authenticate via HS256 Supabase-style JWTs; mint demo tokens through a gated dev-login route.

## Architecture

The first URL segment selects the product; a per-product layout validates the slug and re-mints a product-scoped token when the session's `prd` claim disagrees with the URL.

```mermaid
graph TD
  Browser["Browser (:3137)"] --> Root["app/layout.tsx — fonts, theme boot, AstryxProviders → AppProvider"]
  Root --> Shell["(shell)/layout.tsx — auth gate, TopBar, Sidebar, ShellAssistantDock"]
  Shell --> Prod["[product]/layout.tsx — slug = SKU boundary; switchProduct re-mints token"]
  Prod --> Pages["assistant · approvals · brain · files · sketch · quotes · meetings · exams …"]
  Pages --> CC["src/lib/coreClient.ts (Bearer + x-shinrai-product)"]
  CC -->|/agent/* rewrite| BE["core-be :3001"]
  Pages --> Trust["Citation viewer: highlightQuote.ts → pdfjs text layer"]
  Pages --> Factory["FactoryCadViewport (three.js) + clarify panel + job polling"]
  Root --> Ctx["React Context — src/lib/app-context.tsx (no Redux/Zustand)"]
```

**Design system.** Astryx (`@astryxdesign/core`, `@astryxdesign/theme-neutral`, `@astryxdesign/cli`) compiled via `astryx theme build` from `src/theme/shinrai.theme.ts`, layered over Tailwind CSS v4 (`@tailwindcss/postcss`). Palette is cream/ink/terracotta/gold (accent `#c45c3e` / `#e07a5f`, body bg `#faf6f0` / `#141210`, radius 12px). Modes light/dark/system apply as `data-theme` on `<html>`; an inline boot script reads `localStorage shinrai.prefs` to prevent FOUC. JA fonts are self-hosted (`@fontsource/zen-kaku-gothic-new`, `@fontsource/zen-old-mincho`, zero external font calls); Latin uses Inter + Fraunces via `next/font/google`.

**State.** React Context only (`src/lib/app-context.tsx`) — no Redux/Zustand. Session lives in `sessionStorage` (`shinrai.session`); prefs (locale, theme, product) in `localStorage` (`shinrai.prefs`).

## Public API (backend client)

All backend calls go through `src/lib/coreClient.ts` (~1697 lines). Endpoints hit `core-be` under `/agent/*`, proxied by a `next.config.ts` rewrite (`/agent/:path*` → `beTarget`). See [Chat & voice pipeline](../pipelines/chat.md) and [backend](backend.md) for contract detail.

| Lane | Representative calls | Notes |
| --- | --- | --- |
| Chats / turns | `chats` CRUD, `chats/:id/turns` (SSE via `consumeSse`), `suggest`, `clarify` | Streamed grounded turns |
| Durable run | `active-run`, `runs/:id/events?after_seq`, `runs/:id/stop` | Resume in-flight turn after reload |
| Files / citations | `files` list/delete, `ingest` (octet-stream `async=1`), `files/:id/pages/:page` | Page render returns `x-page-*-pts` headers |
| Brain / search | `search` (omnisearch), `brain/search`, `brain/memory` | Memory v2 facts |
| Approvals | `approvals`, `approve`, `reject` | The outward-action moat |
| Email | `inbox/threads`, archive/trash/read/unread, `summarize`, `imap/*`, `oauth/google/*` | Shared corp + factory |
| Meetings / voice | `meetings/:id/audio`, `meetings/:id/minutes/generate`, `transcribeAudio → /agent/transcribe` | Dictation shares the [ASR](../services/asr.md) pipeline |
| Factory | `factory/jobs*`, `factory/samples*`, `factory/cases*`, `drawings/threads`, `source-pages` | Always hits core-be directly (long renders) |
| PageAgent | `ui/plan` (503 → `page_agent_disabled`) | DOM plan+execute lane |

!!! info "API base resolution"
    Prod `https://shinrai-api.shristyverse.com`; localhost `http://localhost:3001` (auth) / `:3051` (proxy); otherwise `NEXT_PUBLIC_SHINRAI_API_BASE`. `agentApiBase()` bypasses the Next rewrite for long uploads. Factory routes **always** target core-be directly.

## Internal flow

### The citation / bbox TRUST viewer

The trust substrate proves each grounded claim against its source document.

1. A grounded turn returns `BrainSearchResult` items carrying the quote text and `bbox: [x,y,w,h] | null` (`evidence_type` chunk | table).
2. `coreClient.getFilePage(fileId, page)` fetches the rendered page as an object-URL plus `x-page-width-pts` / `x-page-height-pts` / `x-page-count` headers (defaults `595` / `842` if absent) so bboxes scale onto true PDF point-space.
3. `src/lib/citations/highlightQuote.ts` lazy-loads pdfjs (`getPdfJs`, worker `pdf.worker.min.mjs`). `highlightQuote(textDivs, quote)` strips to letters+digits across scripts (`\p{L}\p{N}`, JA+EN), splits the quote on `...`/`…`, **fuzzy-matches** against the concatenated text layer, and wraps matches in `<span class="pdf-text-highlight">`. `highlightPlainText` is the non-PDF fallback (`doc-text-highlight`).
4. `src/components/sources/DocView.tsx` renders the page (zoom 0.5–3.0, per-page text layer) and scrolls to the first `.pdf-text-highlight`; `CitationDocPanel`, `CitationEvidencePanel`, `CitationFlyIn`, and `RelevantQuotes` present evidence around it.

!!! tip "Best-effort by design"
    pdfjs highlighting is fuzzy and best-effort: when a quote is not found `highlightQuote` returns `false` and the viewer degrades without crashing.

### The Factory CAD cockpit

The Factory SKU (`[product]/sketch/page.tsx`, `src/components/factory`) turns a sketch/drawing into OpenSCAD → STL/STEP/DXF.

- **Viewport** — `FactoryCadViewport.tsx`: three.js `WebGLRenderer`, `OrbitControls`, `STLLoader`, `GLTFLoader`; iso/top/front/right views; STL + GLB (mesh).
- **Clarify** — `FactoryClarifyPanel.tsx`: operator IR clarification (units, width/height, extrude, holes, revolve/plate/extrude modes, polygon points, part select/split). Supporting panels: `FactorySpecPanel`, `FactoryToleranceTable` (requested vs resolved), `FactoryProvenancePanel` (source vs addition), `FactoryEvalPanel` (gated by `NEXT_PUBLIC_SHINRAI_FACTORY_EVAL_PANEL=1`), `FactoryRfqCockpit`, `FactoryWorkflow`, `SketchPipelineDock`.
- **Job lifecycle** (`coreClient.ts`): `POST` job → `202 + id` → `waitForFactoryJob` polls (30-min deadline, 2s tick, ≤8 transient-net retries). Terminal states `ready | failed | needs_clarify`; readiness `draft | review_required | quote_ready`. Artifacts (`scad/stl/step/dxf/cadquery/mesh`) resolved via `factory*Url()` helpers. Idempotency via `X-Idempotency-Key: crypto.randomUUID()` on IR/instruct. Last job persisted to `localStorage shinrai.factory.last_job`.

```mermaid
graph LR
  Sketch["sketch upload / sample"] --> Post["POST factory job"]
  Post --> Poll["waitForFactoryJob — 2s tick, 30-min deadline, ≤8 retries"]
  Poll -->|needs_clarify| Clarify["FactoryClarifyPanel → re-instruct (idempotent)"]
  Clarify --> Poll
  Poll -->|ready| Ready{"readiness"}
  Ready -->|draft| Draft
  Ready -->|review_required| Review
  Ready -->|quote_ready| Quote["quotes/draft"]
  Poll -->|failed| Fail["factory_service_unavailable"]
```

### Auth & route ownership

- **JWT** — Supabase-style HS256 signed with `SUPABASE_JWT_SECRET` (shared with core-be), held in `sessionStorage.shinrai.session`; the legacy `localStorage.shinrai.session` is actively removed. The client decodes only `exp`/`prd` (unverified — core-be verifies the signature).
- **Dev login** — `api/dev-login/route.ts` is an on-prem demo path gated by `SHINRAI_ALLOW_DEV_LOGIN=1`, needing `SUPABASE_JWT_SECRET`, minting a 12h HS256 JWT (`sub/tid/prd/role`) for allow-listed tenants only (`tenant-corp-0001`, `tenant-edu-0001`, `tenant-factory-0001`). The panel is shown when `NEXT_PUBLIC_SHINRAI_DEV_LOGIN=1`.
- **Route ownership** (`src/lib/product-routes.ts`) — `PRODUCT_SLUGS = ["corporate","education","factory"]`; `CORP_ONLY_SEGMENTS = {calendar, meetings}`, `EDU_ONLY_SEGMENTS = {grading, exams}`, `FACTORY_ONLY_SEGMENTS = {cases, drawings, sketch, quotes}`. Email is shared corp + factory. `[product]/layout.tsx` validates the slug, redirects a segment to its owning product, and calls `switchProduct` (core-be `/auth/switch-product`) to re-mint a product-scoped token on `prd` ↔ URL mismatch.

## Configuration

| Env var | Scope | Purpose |
| --- | --- | --- |
| `NEXT_PUBLIC_SHINRAI_API_BASE` | client | API origin override |
| `CORE_API_PROXY_TARGET` | server | Rewrite target for `/agent/*` and `/health` (default `http://127.0.0.1:3051`) |
| `NEXT_PUBLIC_SHINRAI_DEV_LOGIN` | client | Show dev-login panel |
| `SHINRAI_ALLOW_DEV_LOGIN` | server | Enable `/api/dev-login` route |
| `SUPABASE_JWT_SECRET` | server | Dev-login JWT signing (shared with core-be) |
| `NEXT_PUBLIC_SHINRAI_DISABLE_SIGNUP` | client | Hide signup tab |
| `NEXT_PUBLIC_SHINRAI_FACTORY_EVAL_PANEL` | client | Show Factory eval panel |

**Ports & scripts.** `npm run dev` → `next dev -p 3137`; `npm run build` → `next build` (output `standalone`); `npm start` → `next start -p 3137`. `npm run theme:build` compiles the Astryx theme; `npm run typecheck` runs `tsc --noEmit`; `npm run test:unit` runs the native node test runner over `tests/unit/*.test.mts`.

!!! note "Security headers / CSP"
    `next.config.ts` sets a strict CSP with a `connect-src` allow-list (API origin + localhost `3001`/`3051`), HSTS, `X-Frame-Options: DENY`, `Permissions-Policy: microphone=(self)` (for voice/dictation), `nosniff`, and `no-referrer`. `poweredByHeader` is `false` and `reactStrictMode` is on.

## Key files

| Path | Role |
| --- | --- |
| `projects/shinrai/frontend/src/app/(shell)/[product]/layout.tsx` | SKU boundary — slug validation + token re-mint |
| `projects/shinrai/frontend/src/lib/product-routes.ts` | Per-product route ownership |
| `projects/shinrai/frontend/src/lib/coreClient.ts` | Backend client (Bearer + `x-shinrai-product`, 401 latch) |
| `projects/shinrai/frontend/src/lib/citations/highlightQuote.ts` | Citation fuzzy-match into pdfjs text layer |
| `projects/shinrai/frontend/src/components/sources/DocView.tsx` | Original-document render + highlight |
| `projects/shinrai/frontend/src/components/factory/FactoryCadViewport.tsx` | three.js CAD viewport |
| `projects/shinrai/frontend/src/lib/app-context.tsx` | React Context app state |
| `projects/shinrai/frontend/src/app/api/dev-login/route.ts` | Gated on-prem demo login (HS256 JWT) |
| `projects/shinrai/frontend/src/theme/shinrai.theme.ts` | Astryx theme source |
| `projects/shinrai/frontend/next.config.ts` | Rewrites, CSP, security headers |

## Extension points

- **Add a product** — extend `PRODUCT_SLUGS` + `*_ONLY_SEGMENTS` in `product-routes.ts`, the i18n catalog (`src/lib/i18n.ts`), and the login pills.
- **Add an API call** — new function in `coreClient.ts` reusing `apiFetch`/`headers()` (auto auth + 401 handling).
- **Factory pipeline stages** — `factoryPipeline.ts` (`pipelineStageFromStatus`, `publish*` events).
- **i18n** — `src/lib/i18n.ts` catalogs (`catalogs[locale]`, `Messages`, `Product`, `PRODUCT_LOGO`).

## Failure modes & debugging

- **401 anywhere** — `notifyUnauthorized()` sets the global `authBlocked` latch, suppressing all further agent calls until fresh login (`resetAuthBlock`); the unauthorized handler clears the session and redirects to `/login?reason=session_expired`. Expired JWTs are caught client-side before fetch (`sessionAuth.isJwtExpired`, 30s skew).
- **Factory long polls** — transient network errors retried ≤8×, else `factory_service_unavailable`; the 30-min deadline throws `"factory job timed out"`.
- **HTML where JSON expected** — `readFactoryJson` raises an explicit "session or API base may be wrong" error.
- **Gmail 429** → `RateLimitedError`; inbox `502` → empty list.
- **Citation miss** — pdfjs highlight is best-effort; a missing quote returns `false`, no crash.

## Future improvements / known gaps

!!! note "Clean tree"
    No `TODO`/`FIXME`/`XXX`/`HACK` markers exist in `frontend/src` (grep clean); the codebase uses dated inline notes (e.g. `"live-debugged 2026-06-11"`) instead. No open architectural gaps were recorded for the frontend during recon.

## Related

- [Chat & voice pipeline](../pipelines/chat.md)
- [ASR voice→text sidecar](../services/asr.md)
- [Backend service (core-be)](backend.md)
- [Authentication](authentication.md)
- [Factory CAD](cad.md) · [Factory architecture](factory.md)
- [Glossary](../glossary.md)
