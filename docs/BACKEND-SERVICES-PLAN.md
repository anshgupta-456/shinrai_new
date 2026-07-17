# BACKEND SERVICES PLAN — what the ported preset frontend still needs
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Created 2026-07-13, after the FE was ported to the **Homepage Presets** design
> (Home · Assistant · Email · Calendar · Meetings · Files · Brain · Approvals).
>
> **Why this exists.** The preset design introduced UI surfaces that have **no backend behind them**
> (triage chips, labels, briefing, policy checks, delegates, connector stats, meeting suggestions…).
> Every ported page therefore renders the preset's **sample content as a fail-soft fallback** and swaps
> to real data when a backend exists (`usingSample` pattern, see `frontend/src/app/(shell)/[product]/email/page.tsx`
> — the reference implementation). **Shipping a service below = flipping one page from sample → real.**
> Nothing here is fabricated in production: where no service exists, the surface is sample/advisory only.

---

## 0. How to read this
- **Exists** = wired to a real endpoint today, works when the WS backend is up.
- **Gap** = the UI renders it, but it is sample/static/hardcoded. Listed with a proposed endpoint.
- Each gap names the **surface it feeds**, so you can see the blast radius of building it.
- ⚠️ marks an item with an invariant constraint (moat / on-prem egress / separation).
- ✅ = **shipped**. Keep this file current as slices land.

### Status board

| Slice | State |
|---|---|
| **E1** inbox triage buckets | ✅ shipped 2026-07-13 (`3c0389e`) — deterministic, no model call |
| **E2** Gmail labels + filter | ✅ shipped 2026-07-13 (`3c0389e`) — deterministic, no AI |
| E3 starred · E4 inbox search | ▶ next (small, same lane) |
| **A1** Today's Briefing | ✅ shipped 2026-07-13 — deterministic, grounded, cached, auditable |
| **A2** connector framework (Gmail · Calendar · GitHub) | ✅ shipped 2026-07-13 — normalized layer + fail-safe registry + encrypted GitHub creds |
| P1 approval metadata | ▶ then (P2–P4 follow) |
| B1 brain source-type · B2 recent asks | ⏳ deeper (ingest change + backfill) |
| C1 calendar suggestions | ⏳ needs moat wiring |
| S1 weather · S6 quotes · S5 tasks | ⏳ founder decisions / cosmetic |

---

## 1. BASELINE — what already exists (do not rebuild)
The majority of the app is already backed by real services:

| Domain | Real surface today |
|---|---|
| **Auth** | `POST /auth/login`, `/auth/signup`, `/auth/switch-product`; dev tenant login behind `SHINRAI_ALLOW_DEV_LOGIN` |
| **Inbox** | `listInboxThreads`, `getInboxThread`, `summarizeInboxThread` (AI overview), `markInboxThreadRead/Unread`, `archiveInboxThread`, `trashInboxThread`, compose→send (moat-gated) |
| **Calendar** | `listCalendarEvents`, `getGoogleStatus`, event create/update via `EventModal` (moat-gated) |
| **Approvals** | `listApprovals` (pending/approved/rejected), `approveDraft`, `rejectDraft` — the HMAC moat + 信 hanko seal |
| **Assistant** | `postTurn` (SSE), `getChatTurns`, `listChats`, `upsertChat`, `renameChat`, `deleteChat`, `resumeRun`, `stopRun`, `getActiveRun`, `getSuggestions` |
| **Brain** | `POST /agent/brain/search` (dense+BM25→RRF→rerank), `listMemoryFacts`, bbox citation panel (the TRUST moat) |
| **Files** | `listFiles`, `ingestFile`, `getFileContent/Text/Preview/Page/Audio`, `deleteFile` |
| **Meetings** | `uploadMeetingAudio`, `transcribeAudio` (ASR), `generateMeetingMinutes` (→ moat writeback) |
| **Factory** | cases, jobs, samples, quotes, clarify, IR update, SCAD/STEP/DXF |
| **Connectors** | Google OAuth (`/agent/oauth/google/*`), IMAP connect/status |
| **Search** | `omnisearch` (federated ⌘K) |
| **Shell** | Approvals bell (real pending count via `listApprovals`) |

---

## 2. THE GAPS

### 2.1 Email — *highest value, logic already exists*
| # | Service | Endpoint | Feeds (was sample) |
|---|---|---|---|
| E1 | ✅ **Triage buckets** | `GET /agent/inbox/triage` | The hero chips **Needs reply · Waiting on · FYI**. **Shipped deterministic** (direction + read state) — no model call, no extra quota. **"Auto-archived" was dropped**: nothing archives mail here, so no honest number exists; it shows in sample/preview only. Per-thread *category* is served by E2's real labels instead of an AI category. |
| E2 | ✅ **Labels** | `GET /agent/inbox/labels` + `?label=` filter | The **Labels rail** + the per-thread tag chip — both now real (`label_ids` was already on the wire; the FE type just never declared it). Gmail's arbitrary user colour is mapped to the preset palette by hashing the label name (stable per label) rather than injecting raw hex. |
| E3 | **Starred folder** | extend `EmailFolderId` + Gmail `STARRED` label | The **Starred** nav item renders but does nothing. `EmailFolderId` is only `inbox\|sent\|drafts\|trash`. |
| E4 | **Inbox search/filter** | `GET /agent/inbox/threads?q=` | The **Filter** control in the list header is decorative. |

!!! note "E1 landed deterministic, not AI (2026-07-13)"
    The original plan proposed reusing `lib/google/triage.ts`'s model classifier. In build it turned
    out message **direction** answers the buckets exactly — so `triageBucket()` is a pure function
    (unit-tested, `google_triage.test.mts`), listing costs zero model calls, and the AI classifier
    stays where it earns its keep: the reader's per-thread overview.

**Note (E1):** the BE *already has* the classification logic in `BE/src/lib/google/triage.ts` (used for the reader
overview). It has **no endpoint** that returns a per-thread category + inbox-wide counts. This is mostly an
exposure + caching job, not new AI work. Cache keys must include `output_locale` (existing gotcha: triage/overview
cache on locale and regenerate on UI-locale mismatch).

Sketch:
```jsonc
// GET /agent/inbox/triage?folder=inbox&limit=50&locale=ja
{
  "counts": { "needs_reply": 5, "waiting_on": 8, "fyi": 24, "auto_archived": 61 },
  "threads": { "<thread_id>": { "category": "finance", "urgency": "urgent", "needs_reply": true } }
}
```

### 2.2 Assistant + Home
| # | Service | Endpoint | Feeds |
|---|---|---|---|
| A1 | ✅ **Today's Briefing** | `GET /agent/briefing` | The Assistant + Home "Today's briefing". **Shipped deterministic** — counted `NormalizedSignal`s → fixed bilingual templates, **no model call**, so it cannot fabricate; each line carries `sources` + `evidence`. Also fenced into the Assistant turn via `extraInstructions` (one reasoning pipeline). BE-cached per-ns (60s). |
| A2 | ✅ **Connector framework** | `GET /agent/connectors` (+ github link/unlink) | The Assistant "Grounded on" rail **and** Brain's "Connected sources" (same `ConnectorRail` component). Connectors: Gmail · Google Calendar · GitHub. Normalized layer + fail-safe registry; GitHub PAT encrypted via the existing `tokenStore`. |
| A3 | **Morning routine** | agent action | The "Run morning routine" button. ⚠️ Any resulting sends/edits must mint moat drafts. Not built — briefing lines instead deep-link into the Assistant, which answers grounded on the same facts. |

!!! note "A1/A2 landed as a reuse, not a new subsystem (2026-07-13)"
    Requirement was "no second AI pipeline, reuse existing orchestration". Delivered exactly that:
    the briefing is **deterministic** (so grounded-over-generative is structural, not a prompt hope),
    Gmail bucketing reuses E1's `triageBucket`, GitHub credentials reuse the Google `tokenStore`
    encryption, and the Assistant grounds via the same `extraInstructions` path memory already uses.
    Weather/policy/approval-AI were explicitly **not** built.

### 2.3 Calendar
| # | Service | Proposed endpoint | Feeds |
|---|---|---|---|
| C1 | **Meeting-hygiene suggestions** | `GET /agent/calendar/suggestions` | The "**Suggested**" indigo card ("Decline the 4 PM sync — no agenda posted and Sana is out"). ⚠️ **"Decline politely" must mint a moat draft**, never send directly. |

### 2.4 Brain
| # | Service | Proposed endpoint | Feeds |
|---|---|---|---|
| B1 | **Chunk source-type** | GBrain returns `source_type` on hits | The **5 source tabs** (All / Documents / Mail / Meetings / Memory) have no real counts — GBrain returns document/table chunks with no type classification. Deeper: needs an **ingest-side** change to stamp `source_type` at index time (and a backfill). |
| B2 | **Recent queries** | `GET /agent/brain/recent` | "**Recent asks**" — currently `localStorage`, so not cross-device. |

### 2.5 Approvals — *the biggest gap*
The moat itself is real; the **context around it** is not.

| # | Service | Proposed endpoint | Feeds |
|---|---|---|---|
| P1 | **Richer approval metadata** | extend `ApprovalRow` | **Requester** line, **priority/due** tone chip (Overdue/Today/This week), and **context chips** (linked thread/doc). `ApprovalRow` today only carries `title`, `summary`, `action_kind`, `expires_at`, `meta`. |
| P2 | **Policy engine** | `GET /agent/approvals/:id/policy` | "**Policy checks**" ("Budget within Q3 cap", "Two signers present", "Vendor risk · pending"). |
| P3 | **Delegation** | `GET /agent/approvals/delegates` | "**Delegates**" ("Arjun · Platform up to ¥5M"). |
| P4 | **AI recommendation** | `GET /agent/approvals/:id/recommendation` | "**Assistant recommends**" card. ⚠️ **Advisory only — must never auto-approve or pre-sign.** The signature remains the sole authorization (sacred invariant). |

### 2.6 Shell / misc
| # | Item | Status | Note |
|---|---|---|---|
| S1 | **Weather pill** (`18° Tokyo, clear`) | **hardcoded** in `AppChrome.tsx` | ⚠️ **Founder decision.** Wiring it = an outbound call to a weather provider. No tenant data leaves, but it is still external egress on a client-site appliance. Options: (a) wire a provider + allowlist the host, (b) make it client-configurable/off by default, (c) **remove it**. |
| S2 | **Notifications** | bell = pending-approval count only | A real feed needs `GET /agent/notifications` (approvals + mail + calendar + factory events). |
| S3 | **Files → "Spaces"** | derived from folder names | Needs a collections service only if real collections are wanted. |
| S4 | **Files → "Access & safety"** | static | Needs permissions/PII signals. Low priority. |
| S5 | **Home → ritual / mood / tasks** | `localStorage` only | Needs a small tasks/personal service for cross-device persistence. |
| S6 | **Home → quotes** | hardcoded | **Deferred by founder (2026-07-13).** Wanted: rotating quotes, with famous **Japanese** quotes when locale = `ja`. Follows the locale rule (chrome follows UI locale). Tracked separately, not in this plan's scope. |

---

## 3. SUGGESTED ORDER
1. **E1 + E2 (Email triage + labels)** — biggest visible win; the classification logic already exists in the BE, it only needs endpoints + caching.
2. **A1 + A2 (Briefing + connectors)** — one pass unlocks the Assistant rail, Brain's sources panel, and Home.
3. **P1 (Approval metadata)** — makes the moat surface real (requester/context/priority). P2–P4 (policy/delegates/recommendation) follow as a second slice.
4. **B1 (Brain source-type)** — deeper: ingest-side classification + backfill.
5. **C1 (Calendar suggestions)** — nice-to-have; needs moat wiring for the decline action.
6. **S1/S6 (weather, quotes)** — cosmetic; S1 needs a founder call on egress.

---

## 4. INVARIANTS THAT APPLY TO EVERY SERVICE HERE
1. **Moat** — any service that *proposes* an action (P4 recommendation, C1 decline, A3 morning routine) is **advisory**. Writes/sends mint an approval draft; the human approves; the signature is the only authorization. The frozen 10-member `ApprovalActionKind` union **never widens**.
2. **On-prem** — no cloud LLM/embed/OCR on tenant data. S1 (weather) is the only proposed external egress and is therefore founder-gated.
3. **Edu ⟂ Corp ⟂ Factory separation** — `product` comes from the header/verified context, never a body field. Every new endpoint is ns-gated per (tenant × product).
4. **Fail-closed on auth/separation; fail-soft on data** — a down service must degrade to the sample/empty state, never break the page (the `usingSample` pattern already does this FE-side).
5. **Bilingual** — chrome follows UI locale; triage/briefing/summary output must cache per `output_locale` and regenerate on mismatch (existing gotcha).
6. **Cache-Control: `no-store`** on tenant-private reads; new verbs need CORS allow-list updates.
7. **Fast lane vs genius** — triage, briefing prose, suggestions, classification → **fast lane** (`SHINRAI_FASTLANE_URL`, thinking-off). Correctness-critical JA (grading/exams/legal tone) stays on the 26B genius. Do **not** add a reflexion tier on user-waiting surfaces (measured net-negative, 2026-06-14).

---

## 5. OPEN DECISIONS (founder)
- **S1 weather** — wire (external egress), make optional, or remove?
- **P4 recommendation** — ship advisory recommendations at all, or keep Approvals purely human-judgement?
- **B1 source-type** — worth an ingest change + backfill, or collapse the Brain tabs to "All sources"?
- **S5 tasks** — do the Home self-care tiles need server persistence, or stay device-local?
