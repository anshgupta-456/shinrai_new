# SHINRAI Live Browser Audit - 2026-06-18

Scope: public live app at `https://shinrai.shristyverse.com` and API at `https://shinrai-api.shristyverse.com`, plus source inspection in `/Users/shivashish/Desktop/SHINRAI-WS`.

Browser coverage: in-app Browser desktop viewport and mobile viewport `390x844`.

## Executive Summary

The core product is live and broadly functional: login works, corporate assistant/email/calendar/meetings/files/brain/approvals/settings render without console errors, education assistant/files/brain/approvals/grading/exams/settings render with clean empty states, CORS is origin-gated, API auth fails closed without a token, and a corporate token did not expose education files in the probe.

The main issues are productization and hardening gaps:

1. Public demo credentials and an ops dev-login affordance are exposed on the live login page.
2. The public demo account is connected to a real mailbox/calendar and exposes live personal email/calendar data to anyone who uses the published credentials.
3. App pages lack page-level security headers: CSP, HSTS, frame protection, referrer policy, permissions policy, and `X-Content-Type-Options`; frontend also exposes `x-powered-by: Next.js`.
4. JWTs are persisted in `localStorage`, which is high impact while page-level CSP is absent.
5. Some 401 API responses lack `Cache-Control: no-store`.
6. Cross-SKU route guards silently redirect invalid product pages to assistant, which is safe for data but poor UX and makes access-denial behavior ambiguous.
7. Mobile email rows contain very wide subject/preview spans; document overflow is clipped, but readability and hit-target clarity are not "genius" quality.
8. Files delete suppresses delete API failures, risking false-success UI.

## Verified Live Environment

- `GET https://shinrai-api.shristyverse.com/health` returned `200` with `{"service":"shinrai-core-be","version":"0.1.0","boot_marker":"shinrai-be-p9"}` and `Cache-Control: no-store`.
- `GET https://shinrai.shristyverse.com` returned `307` to `/corporate/assistant`.
- Unauthenticated `/corporate/assistant` redirected to `/login`.
- Demo sign-in with the credentials displayed by the page succeeded and landed on `/corporate/assistant`.
- Browser console warnings/errors during route sweeps: none observed.

## Route Sweep

| Route | Live result | Notes |
| --- | --- | --- |
| `/corporate/assistant` | Works | Shows chat history, composer, web toggle, file attach, voice input. Existing chat content includes selected email context. |
| `/corporate/email` | Works | Real Gmail-backed inbox renders. Search narrowed to `1/15`; Compose modal opens without sending. |
| `/corporate/calendar` | Works | Connected calendar renders June 2026 week view and event. |
| `/corporate/meetings` | Works | Meeting cockpit renders event, recording, transcript, minutes sections. Microphone recording not tested because permission would be needed. |
| `/corporate/files` | Works | Shows indexed files and delete affordances. Upload not tested to avoid mutating live data. |
| `/corporate/brain` | Partial | Page and memory panel render. Search UI responds, but no visible result was observed during the short browser wait. |
| `/corporate/approvals` | Works | Pending/Approved/Rejected tabs render; no pending approvals in this session. |
| `/corporate/settings` | Works | Google connected state visible; IMAP advanced settings expand. |
| `/education/assistant` | Works | Education assistant renders with education suggestions. |
| `/education/files` | Works | Empty-state education files page renders. |
| `/education/brain` | Works | Empty/light education brain state renders separately from corporate. |
| `/education/approvals` | Works | Empty approvals state renders. |
| `/education/grading` | Works | Grading cockpit empty state renders. |
| `/education/exams` | Works | Exam authoring empty state renders. |
| `/education/settings` | Works | Google/IMAP settings render for education. |
| `/education/email`, `/education/calendar`, `/education/meetings` | Redirects to `/education/assistant` | Safe route guard, but no explanation. |
| `/corporate/grading`, `/corporate/exams` | Redirects to `/corporate/assistant` | Safe route guard, but no explanation. |

## API and Security Probes

- `GET /agent/files` without token: `401`.
- `GET /agent/approvals` without token: `401`.
- CORS with `Origin: https://shinrai.shristyverse.com`: allowed.
- CORS with `Origin: https://evil.example`: no `Access-Control-Allow-Origin`.
- `POST /auth/login` with demo credentials: `200`, `Cache-Control: no-store`, token returned.
- `POST /auth/login` with bad password: `401`, no `Cache-Control: no-store`.
- Corporate demo token + `x-shinrai-product: corporate` on `/agent/files`: `200`, 49 files.
- Same token + `x-shinrai-product: education` on `/agent/files`: `200`, empty file list. No Corp-to-Edu file leak observed in this probe.

## Findings

### P0 - Public demo exposes real mailbox/calendar data

Evidence:

- Live `/login` displays `Demo: user@shinrai.shristyverse.com / password123`.
- After sign-in, `/corporate/email` shows live messages from a real Gmail mailbox and `/corporate/settings` shows the connected account `sivasis420@gmail.com`.
- Source defaults and display are in `projects/shinrai/frontend/src/app/login/page.tsx:15-17` and `projects/shinrai/frontend/src/app/login/page.tsx:217`.

Impact:

Anyone with the public URL can access the demo account, read live mailbox/calendar-derived data, and inspect indexed files/memory for the shared demo tenant.

Recommended fix:

Remove public demo credentials from the live domain. Use a synthetic seeded mailbox/calendar corpus for public demos, or require per-visitor signup only. If a demo login must remain, it must point to generated demo data and never to founder/personal/real mailbox data.

### P0 - Ops dev-login surface is reachable from the public login page

Evidence:

- The login page exposes `Dev tenant login (ops)` and a tenant picker at `projects/shinrai/frontend/src/app/login/page.tsx:219-250`.
- The live page showed the affordance publicly.

Impact:

Even if `/api/dev-login` is server-gated, exposing the tenant picker teaches attackers the internal auth model and common tenant IDs. If a deployment accidentally enables `SHINRAI_ALLOW_DEV_LOGIN=1`, this becomes direct tenant access.

Recommended fix:

Remove this UI from production builds entirely. Gate it by a compile-time/internal-only flag and assert in deployment that the public live domain cannot render it.

### P1 - Missing browser security headers on app pages

Evidence:

- `GET /login` and `GET /corporate/assistant` did not return CSP, HSTS, `X-Frame-Options`/`frame-ancestors`, `Referrer-Policy`, `Permissions-Policy`, or `X-Content-Type-Options`.
- `GET /login` returned `x-powered-by: Next.js`.
- `projects/shinrai/frontend/next.config.ts:5-21` has rewrites only; no `headers()` hardening.

Impact:

This weakens XSS containment, clickjacking protection, referrer privacy, MIME-sniffing protection, and browser feature lockdown. It also increases the risk of storing JWT in `localStorage`.

Recommended fix:

Add Next `headers()` for all routes. Minimum: `Content-Security-Policy`, `Strict-Transport-Security`, `X-Frame-Options: DENY` or CSP `frame-ancestors 'none'`, `Referrer-Policy: no-referrer`, `Permissions-Policy` denying camera/mic except deliberate recording flows, `X-Content-Type-Options: nosniff`, and disable powered-by (`poweredByHeader: false`).

### P1 - JWT in localStorage with no page-level CSP

Evidence:

- Session token is read/written at `projects/shinrai/frontend/src/lib/app-context.tsx:34-45` and `projects/shinrai/frontend/src/lib/app-context.tsx:95-99`.
- Inline boot script reads the same key at `projects/shinrai/frontend/src/app/layout.tsx:24-34`.

Impact:

Any future XSS can extract the bearer token and call `/agent/*`. This is especially sensitive because the app handles mailbox, calendar, files, approvals, and memory.

Recommended fix:

Prefer an HttpOnly, Secure, SameSite cookie session for browser auth. If localStorage must remain temporarily, ship a strict CSP first and keep token TTLs short.

### P1 - Private/auth failure responses are not consistently `no-store`

Evidence:

- `GET /agent/files` and `GET /agent/approvals` without token returned `401` with no `Cache-Control`.
- Bad `/auth/login` returned `401` with no `Cache-Control`.
- `requireAuth` writes 401 responses without setting `Cache-Control` at `projects/shinrai/BE/src/middleware/auth.ts:103-127`.

Impact:

The repo invariant says tenant-private reads must be `no-store`. Error payloads are low-sensitivity here, but consistency matters for shared proxies and to avoid future leakage when error bodies grow.

Recommended fix:

Set `Cache-Control: no-store` in a global BE middleware before auth/routes, or at least before every auth failure and auth route response.

### P2 - Cross-SKU invalid routes silently redirect to assistant

Evidence:

- `/education/email`, `/education/calendar`, `/education/meetings` redirect to `/education/assistant`.
- `/corporate/grading`, `/corporate/exams` redirect to `/corporate/assistant`.
- Source behavior: `projects/shinrai/frontend/src/lib/useProductSegmentGuard.ts:8-17`.

Impact:

Data separation is not violated in this browser pass, but users get no explanation and testers can confuse route guard behavior with broken navigation.

Recommended fix:

Show a clear "Not available in this product" state with the correct destination, or use a typed 404/403 boundary. Keep the data-plane fail-closed behavior unchanged.

### P2 - Mobile email rows are not polished enough

Evidence:

- Mobile `390x844` had no document-level horizontal overflow, but email subject/preview spans measured far wider than the viewport: examples included `528px`, `1178px`, `1855px`.
- User-visible effect: huge snippets dominate the inbox, with long URLs and dense raw previews.

Impact:

The email cockpit works, but it does not feel like a high-end mobile product. Important sender/urgency information is buried by raw marketing text.

Recommended fix:

Clamp subject to one line and preview to two lines, normalize long URLs, and show AI triage summary before raw body preview when available. Ensure row actions remain reachable without horizontal mental parsing.

### P2 - File delete can silently fail

Evidence:

- `remove()` swallows `deleteFile` errors at `projects/shinrai/frontend/src/components/files/FilesView.tsx:310-313`.

Impact:

The UI can clear confirmation and refresh after a failed delete without telling the user. For a trust-first product, destructive actions need explicit success/failure semantics.

Recommended fix:

Surface a failure toast/state and keep the row selected if delete fails. Only clear confirmation after a confirmed success or 404-as-idempotent success.

### P3 - Rich email rendering allows remote passive loads

Evidence:

- Email iframe CSP permits `img-src data: https:`, `font-src data: https:`, `style-src https:`, and the comment explicitly accepts remote tracking pixels at `projects/shinrai/frontend/src/components/email/EmailShell.tsx:20-35`.
- The iframe sandbox blocks scripts but includes `allow-same-origin allow-popups allow-popups-to-escape-sandbox` at `projects/shinrai/frontend/src/components/email/EmailShell.tsx:228-232`.

Impact:

Opening rich HTML mail can leak viewing/network metadata to remote senders. This is normal for consumer mail clients but conflicts with SHINRAI's on-prem/zero-egress posture unless controlled by policy.

Recommended fix:

Default to blocking remote images/assets, show a per-message "Load remote content" control, and record this as an intentional privacy boundary. Keep script blocking.

## FE/BE/UI Quality Notes

Frontend:

- Strong: product-scoped route model, bilingual copy, good empty states, no console errors in the sweep.
- Needs work: production login should not ship demo/dev affordances; page security headers should be configured in Next; mobile email rows need clamping and better information hierarchy.

Backend:

- Strong: strict CORS by exact origin, JWT algorithm pinned to HS256, API auth fail-closed, authenticated data routes generally use `Cache-Control: no-store`.
- Needs work: auth failure/no-token responses need no-store; live demo tenant must not contain real data; consider rate limiting on `/auth/login` and `/auth/signup` if not already enforced upstream.

UI/UX:

- Strong: core cockpits render, meetings/files/brain/grading/exams have clear task framing, approvals surface exists.
- Needs work: invalid SKU routes need explanatory boundaries, mobile email needs a real mobile composition, and public demo copy should communicate safe synthetic data only.

## Prioritized Fix Plan

1. Immediately disconnect real mailbox/calendar from the public demo tenant or remove public demo sign-in.
2. Remove production rendering of dev-login controls.
3. Add Next security headers and disable `x-powered-by`.
4. Add global BE `Cache-Control: no-store` for all API responses, or at least auth failures.
5. Move browser auth to HttpOnly cookies or reduce localStorage risk with strict CSP and short token TTLs.
6. Replace cross-SKU silent redirects with explicit unavailable/403 pages.
7. Polish mobile email row layout and preview hierarchy.
8. Stop swallowing file delete failures.
9. Add a privacy control for remote email assets.

## Verification Commands Run

```bash
curl -sS -D - https://shinrai-api.shristyverse.com/health
curl -sS -D - https://shinrai.shristyverse.com
curl -sS -D - https://shinrai.shristyverse.com/login
curl -sS -D - https://shinrai.shristyverse.com/corporate/assistant
curl -sS -D - https://shinrai-api.shristyverse.com/agent/files
curl -sS -D - https://shinrai-api.shristyverse.com/agent/approvals
curl -sS -D - -H 'Origin: https://shinrai.shristyverse.com' https://shinrai-api.shristyverse.com/agent/files
curl -sS -D - -H 'Origin: https://evil.example' https://shinrai-api.shristyverse.com/agent/files
curl -sS -D - -H 'Content-Type: application/json' -X POST https://shinrai-api.shristyverse.com/auth/login --data '{"email":"user@shinrai.shristyverse.com","password":"password123","product":"corporate"}'
curl -sS -D - -H 'Content-Type: application/json' -X POST https://shinrai-api.shristyverse.com/auth/login --data '{"email":"user@shinrai.shristyverse.com","password":"wrong-password","product":"corporate"}'
```

Browser actions run:

- Desktop route sweep across corporate and education surfaces.
- Mobile route sweep at `390x844`.
- Email search and compose modal open.
- Brain search control check.
- Settings IMAP advanced panel expansion.
- Console warning/error collection per route.

## Residual Risk / Not Tested

- No destructive actions were executed: no mail sent, no file deleted, no approval accepted/rejected.
- Microphone recording was not accepted, so live recording capture was not tested.
- Upload/ingest was not tested on the live tenant to avoid mutating data.
- Brain search may need a longer wait or API-backed probe; browser result visibility was partial in the short interaction test.
- Greptile/greploop was not run because this was an audit/report-only task with no PR or code change.
