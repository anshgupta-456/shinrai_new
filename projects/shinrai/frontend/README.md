# Frontend (`@shristyverse/shinrai-fe`) — :3137

The Next.js 15 / React 19 product shell for all three SKUs. The App Router segment
`(shell)/[product]/…` **is** the SKU boundary (corporate | education | factory); the
layout re-mints a product-scoped JWT when the URL and session disagree.

- **Styling:** Tailwind v4 + the Astryx design system; theme
  `src/theme/shinrai.theme.ts` (cream/ink/terracotta/gold, light/dark/system via
  `data-theme`). Self-hosted JA fonts — zero external font calls.
- **State:** React Context only (`src/lib/app-context.tsx`); session in
  sessionStorage, prefs in localStorage.
- **TRUST viewer:** `src/lib/citations/highlightQuote.ts` fuzzy-matches quotes into the
  pdfjs text layer; bboxes scale onto true page space via `getFilePage`'s
  `x-page-width/height-pts` headers (`components/sources/*`).
- **Factory cockpit:** `[product]/sketch` + `components/factory/*` — three.js CAD
  viewport (STL/GLB), clarify panel, tolerance table; jobs are async
  (202 → poll → `ready|failed|needs_clarify`).
- **BE client:** `src/lib/coreClient.ts` — `apiFetch` adds `Bearer` +
  `x-shinrai-product`, pre-checks JWT expiry, and fail-closes globally on the first 401.
- **Run:** `npm install && npm run dev` (port 3137;
  `CORE_API_PROXY_TARGET=http://127.0.0.1:3001` proxies `/agent/*`).
- **Tests:** `npm run typecheck && npm run test:unit`.

Security: strict CSP, HSTS, `X-Frame-Options: DENY`, `microphone=(self)` for voice.
Dev login (`/api/dev-login`) only with `SHINRAI_ALLOW_DEV_LOGIN=1` — never in prod.

Docs: [architecture/frontend](../../../docs/architecture/frontend.md) ·
[pipelines/chat](../../../docs/pipelines/chat.md)
