# SHINRAI Client-Test UI/UX Plan - 2026-06-18

Scope: live app at `https://shinrai.shristyverse.com`, desktop and mobile browser sweep, plus source/API surface inspection in `/Users/shivashish/Desktop/SHINRAI-WS`.

Evidence captured:

- 27 authenticated route states across Corporate and Education.
- Desktop screenshots for assistant, email, calendar, meetings, files, brain, approvals, settings, grading, and exams.
- Mobile screenshots for assistant, email, calendar, meetings, files, grading, and exams.
- Sweep artifact: `/tmp/shinrai-uiux-audit-20260618/results.json`.

## Executive Direction

The current product has the right primitives: assistant, product shells, page-specific cockpits, file ingestion, brain search, approvals, meetings, grading, exams, OAuth/IMAP setup, and cross-product route protection. The issue is not absence of features. The issue is that the app still reads like an AI-generated prototype: generic chat-first surfaces, empty states that expose admin setup instead of product value, repeated copy across Corporate and Education, and pages that do not yet prove SHINRAI's core promise in the first client test session.

For client test rounds, the target should be:

1. Every page communicates one professional job-to-be-done in the first viewport.
2. Empty states are demoable and product-specific, not blank or admin-heavy.
3. Agentic behavior is visible as plans, evidence, suggested next actions, and approval status.
4. Trust surfaces are always nearby: citations, source previews, approval consequences, sync status, and audit trail.
5. Corporate and Education feel like two products on shared infrastructure, not one generic UI with different nav labels.

## Cross-Cutting Gaps

### What We Have

- Shared app shell with product-aware navigation.
- Strong moat concept through approvals and explicit approve/reject flow.
- Page-specific routes and components for meetings, files, brain, grading, exams, email, calendar, settings.
- Authenticated APIs for inbox, calendar, files, brain, approvals, meetings, OAuth, IMAP, and chat/runs.
- No horizontal overflow in the latest desktop/mobile sweep.
- Explicit unavailable state for most cross-SKU routes.

### What We Do Not Have Yet

- A client-test onboarding path that demonstrates value without connecting a real mailbox or uploading private files.
- Page-level hierarchy strong enough for an executive or department head to understand each page in five seconds.
- Consistent `h1` and accessibility structure on assistant, email, calendar, and some disconnected states.
- Product-specific empty states for Education files, brain, approvals, settings.
- Page-specific agent state: what the agent inspected, what it is planning, what is blocked, what needs approval.
- High-quality sync/readiness model: last sync, connector health, source count, ingest status, model status, and risk state in one consistent language.
- A design language for trust density: risk, evidence, action impact, citations, approval state, and audit trail.
- A clean decision on Cloudflare Insights beacon vs on-prem zero-egress posture. The latest sweep produced CSP violations for the beacon.

### What We Should Have

- A "client test workspace" mode with synthetic, realistic bilingual data for Corporate and Education.
- A page command center pattern: page title, operational status, primary action, agent recommendation, evidence summary.
- Contextual `AgentBriefing` that is grounded in page data rather than decorative "genius pulse" copy.
- One right empty state per page: safe, bilingual, product-specific, with a single primary action and one secondary route.
- Backend aggregate endpoints where the UI needs page-level summaries instead of stitching many raw endpoints client-side.
- A route guard policy that explains invalid product routes and never renders bare partial pages.

## Page Plans

### Corporate Assistant

Current state:

- Works as a generic chat surface with starter chips, attachment, web search toggle, voice input, and chat rail.
- No page `h1` in the observed route.
- The first viewport does not strongly communicate "enterprise agentic workspace".

Design target:

- Make it the Corporate Command Center, not only a chat box.
- First viewport: "Corporate Assistant", current data readiness, active connectors, pending approvals, recent sources, and one primary prompt area.
- Chat history should be secondary to current work: active task, plan, evidence, and approval status.

FE work:

- Add semantic page header and status strip.
- Convert starter chips into state-aware actions: "Summarize today's calendar", "Triage unread mail", "Find contract obligations", "Draft follow-up from meeting".
- Show disabled/explained actions when mailbox/calendar/files are disconnected.

BE/agentic work:

- Add or compose a lightweight `/agent/workspace/summary` endpoint with connector status, recent files, pending approvals, and last successful sync.
- Agent suggestions should be generated from actual available data, not static prompts.

### Corporate Email

Current state:

- Disconnected tenant shows "Connect Google to read your mail" plus long admin setup instructions.
- No page `h1` in disconnected state.
- Existing APIs support thread lists, thread detail, Google status, pending approvals, and assistant dock.

Design target:

- Email should feel like an executive triage cockpit: urgent threads, waiting-on-me, needs approval, follow-up candidates, and inbox evidence.
- Admin setup belongs in settings or an expandable technical panel, not the primary empty state.

FE work:

- Add page header: "Email".
- Primary disconnected state: "Connect mailbox" with privacy/on-prem note and synthetic preview option.
- Inbox layout: left thread list, center conversation, right agent panel for summary, extracted asks, draft actions, and source snippets.
- Mobile: sender/subject one-line, preview two-line, AI triage label before raw snippet.

BE/agentic work:

- Add triage metadata when available: urgency, needs reply, owner, due date, source confidence.
- Connector status should include last sync, failure reason, scopes, and account identity.

### Corporate Calendar

Current state:

- Disconnected state mirrors Google setup.
- Existing APIs list calendar events and Google status.
- It lacks a strong scheduling/availability workflow.

Design target:

- Calendar should be a planning cockpit: day/week agenda, conflicts, prep needs, meetings without minutes, and scheduling suggestions.

FE work:

- Add `h1`, week/day segmented control, current date context, and high-signal event cards.
- Disconnected state should show a realistic week preview and "Connect calendar".
- Show "prep needed", "recording available", "minutes missing", and "approval pending" badges.

BE/agentic work:

- Provide event enrichment: related files, related emails, meeting record/minutes state.
- Add a conflict/prep summary endpoint or computed page model.

### Corporate Meetings

Current state:

- Best current structure: `Meetings`, quick workspace, recordings, minutes.
- Supports calendar events, recording upload, minute generation, approvals, and audio playback paths.
- Empty state says no meetings in a two-week window.

Design target:

- Make this the flagship page for client tests. It should demonstrate audio-to-transcript-to-minutes-to-approval.

FE work:

- Split into three clear lanes: Upcoming, Live/Recording Workspace, Approved Minutes.
- Meeting detail should show agenda, participants, recording, transcript timeline, speaker labels, generated minutes, action items, and approval state.
- Empty state should offer upload recording, create ad-hoc meeting, or load demo meeting.

BE/agentic work:

- Expose meeting state as a single aggregate: event, files, transcript segments, minutes draft, approval id, errors.
- Add transcript quality/status indicators and clear regenerate vs approve semantics.

### Corporate Files

Current state:

- Upload and file list exist.
- Agent briefing mentions recent uploads and obligations.
- File preview/content APIs exist.

Design target:

- Files should be a document intelligence library, not only upload storage.

FE work:

- Add filter tabs: All, Processing, Ready, Needs review, Recently used.
- Show each file's ingest status, source type, page count, citation readiness, and last agent use.
- Add preview pane with extracted text, page thumbnails, bbox citations, and "ask about this file".

BE/agentic work:

- Return richer ingest state and extraction quality.
- Add file-level "ready for grounded answer" and "has visual/text/tables" flags.

### Corporate Brain

Current state:

- Brain page has search and memory panel.
- Empty tenant can say "Knowledge base ready", which overstates readiness.

Design target:

- Brain should show knowledge coverage: what SHINRAI knows, what sources support it, and where the gaps are.

FE work:

- Add corpus coverage cards: documents indexed, memories, recent citations, stale sources, disconnected sources.
- Search results should show source type, page/region, confidence, and direct preview.
- Separate "memory" from "documents" visually.

BE/agentic work:

- Add corpus stats endpoint per tenant/product.
- Add citation-quality metadata and stale-source warnings.

### Corporate Approvals

Current state:

- Clear empty state and pending/approved/rejected model.
- This page already carries the moat story.

Design target:

- Approvals should be the trust cockpit: every AI action that could affect the world waits here with consequence clarity.

FE work:

- Add risk tiers, action-kind icons, target account/source, exact consequence, and before/after diff.
- Approval detail should show HMAC/seal status in human language, not cryptographic noise.
- Add audit timeline for approved/rejected items.

BE/agentic work:

- Return structured impact metadata per approval kind.
- Ensure approval drafts link back to source evidence and originating conversation/run.

### Corporate Settings

Current state:

- Contains connected accounts, Google setup help, and IMAP form.
- It mixes end-user connection status with admin setup.

Design target:

- Settings should separate "My connections" from "Deployment/admin setup".

FE work:

- Tabs or sections: Accounts, Sync health, Privacy/data retention, Deployment health, Advanced setup.
- Hide admin instructions behind an advanced disclosure.
- Show last sync, account, scopes, failure state, and disconnect controls.

BE/agentic work:

- Provide connector health with last sync timestamp, last error, scopes, and data counts.

### Education Assistant

Current state:

- Same assistant shell as Corporate with education suggestions.
- No page `h1`.

Design target:

- The assistant should be a teacher/coordinator cockpit: grade, create exam, summarize source materials, draft feedback.

FE work:

- Education-specific header and readiness: submissions, source materials, pending grade approvals, published exams.
- State-aware prompts connected to grading/exams/files.

BE/agentic work:

- Workspace summary should be product-specific and never mention corporate connectors unless enabled for education.

### Education Files

Current state:

- Reuses generic files language.

Design target:

- Files should be course/source material management: rubrics, submissions, answer sheets, source readings, exam references.

FE work:

- File type taxonomy for education.
- Upload flows for rubric, submission batch, source material, answer key.
- Preview should highlight rubric criteria and exam/source traceability.

BE/agentic work:

- Add education file categories and metadata where needed.

### Education Brain

Current state:

- Same brain page as Corporate.

Design target:

- Brain should show curriculum/source coverage and rubric memory, not generic enterprise memory.

FE work:

- Coverage by course/source/rubric.
- Search result cards should distinguish source material, rubric, submission, generated exam, and feedback.

BE/agentic work:

- Product-specific corpus stats and source-type filters.

### Education Approvals

Current state:

- Same approvals shell.

Design target:

- Approvals should focus on grade commits, exam publishing, and student feedback release.

FE work:

- Education action-kind copy, risk language, and evidence layout.
- Show student-visible output preview before approval.

BE/agentic work:

- Approval impact metadata should include affected students/classes/exams when available.

### Education Grading

Current state:

- Solid skeleton: submissions, awaiting seal, committed grades.
- Upload and "grade this submission" affordances exist.

Design target:

- Grading should be a high-trust review workspace: submission viewer, rubric scoring, evidence, feedback, and approval.

FE work:

- Three-pane detail: submission/source, rubric/evidence scoring, feedback/approval.
- Rubric editor with criteria, points, confidence, override, and comments.
- Batch queue with state: ungraded, AI draft, needs review, approved.

BE/agentic work:

- Return grading draft schema with criterion-level evidence and uncertainty.
- Link grade approval to exact rubric/source/submission versions.

### Education Exams

Current state:

- Source materials, awaiting seal, published exams.
- Draft/publish affordances exist.

Design target:

- Exam Authoring should feel like a controlled assessment builder.

FE work:

- Add exam blueprint: topics, difficulty mix, question types, duration, learning outcomes.
- Question editor with answer key, rubric, source citation, and difficulty.
- Publish preview before approval.

BE/agentic work:

- Exam draft schema should include blueprint, source coverage, answer key, rubric, and approval metadata.

### Education Settings

Current state:

- Reuses corporate Google/IMAP setup.

Design target:

- Settings should be education-specific unless mail/calendar is explicitly enabled for a school deployment.

FE work:

- Show education connectors first: class roster/source storage/LMS placeholders if available.
- Move mail/calendar connectors behind "Optional integrations" or hide per product capability.

BE/agentic work:

- Product capability endpoint should drive settings sections.

### Invalid Product Routes

Current state:

- Most invalid direct routes show a clear unavailable state after the latest fix.
- Latest sweep found `/education/meetings` still rendered a bare "Meetings" state instead of the explicit unavailable boundary.

Design target:

- Every invalid product route should render the same respectful boundary: "Not available in this product", with one destination and no partial page UI.

FE work:

- Audit route guard and page-level capability checks for `/education/meetings`.
- Add a small test matrix for Corporate-only and Education-only routes.

## Implementation Slices

### Slice 1 - Client-Test Foundation

- Add consistent `h1` and page headers to assistant, email, calendar, and disconnected states.
- Replace admin-heavy disconnected states with product empty states.
- Fix `/education/meetings` unavailable behavior.
- Decide Cloudflare beacon policy; for on-prem posture, disable/remove rather than weaken CSP.
- Add route/a11y tests for product-only routes.

Verification:

- Desktop/mobile route sweep.
- Axe or equivalent semantic check for page headings.
- Console must be clean, including CSP.

### Slice 2 - Demo Workspace and Onboarding

- Add synthetic bilingual client-test data for Corporate and Education.
- Add onboarding checklist: connect/upload/ask/approve.
- Add "load demo workspace" or seeded tenant flow that never touches real personal data.

Verification:

- Fresh signup can complete a meaningful demo without external credentials.
- No real mailbox/calendar/file data appears in demo mode.

### Slice 3 - Page Command Center Pattern

- Build reusable page header/status/primary-action pattern.
- Upgrade `AgentBriefing` into page-aware operational cards.
- Add page-specific right rail or inline agent plan/evidence block.

Verification:

- Every primary route explains status, next best action, and evidence in the first viewport.

### Slice 4 - Corporate Cockpits

- Email triage cockpit.
- Calendar planning cockpit.
- Meetings flagship workflow.
- Files document intelligence library.
- Brain knowledge coverage.
- Approvals trust cockpit.

Verification:

- End-to-end client script: triage email, prepare meeting, upload file, ask grounded question, generate minutes, approve draft.

### Slice 5 - Education Cockpits

- Education assistant readiness.
- Education file taxonomy.
- Grading review workspace.
- Exam blueprint and publishing workflow.
- Education-specific brain and approvals.

Verification:

- End-to-end client script: upload source/rubric/submission, draft grade, review evidence, approve grade, draft exam, approve publish.

### Slice 6 - Backend Page Models

- Add page summary endpoints where client-side stitching is weak.
- Add connector health/status fields.
- Add corpus and ingest readiness metadata.
- Add approval impact/evidence metadata.
- Add product capability endpoint.

Verification:

- Contract tests for each page model.
- UI renders degraded states honestly when data is missing.

### Slice 7 - Mobile and Accessibility Polish

- Tune mobile hierarchy, hit targets, sticky primary actions, row clamping, and long text handling.
- Ensure keyboard and screen-reader semantics for approvals, uploads, dialogs, and page navigation.

Verification:

- Mobile route sweep at `390x844`.
- Keyboard-only smoke for primary actions.
- No horizontal overflow and no clipped critical controls.

## Client-Test Script Target

Corporate:

1. Open Corporate Assistant and see workspace readiness.
2. Triage mailbox or demo mailbox.
3. Inspect calendar prep needs.
4. Upload a document and ask a grounded question with citations.
5. Record/upload a meeting, generate minutes, and approve the draft.
6. Review approval audit trail.

Education:

1. Open Education Assistant and see class/source readiness.
2. Upload source material, rubric, and submission.
3. Generate grading draft with evidence.
4. Approve grade release.
5. Draft an exam from sources.
6. Review source coverage and publish through approval.

## Non-Negotiable Quality Bar

- No page ships as a generic AI chat wrapper.
- No empty state exposes raw admin instructions as the main user experience.
- No demo path uses real personal mailbox/calendar data.
- No agent suggestion appears if the required data source is disconnected without saying so.
- No approval action lacks consequence clarity.
- No grounded answer lacks source visibility when sources exist.
- No route renders a bare partial page for an unavailable product capability.
