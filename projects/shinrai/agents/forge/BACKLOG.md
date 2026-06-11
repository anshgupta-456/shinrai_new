# FORGE BACKLOG — PM-curated tasks the project builds for itself
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Format per task (forge.py picks the FIRST unchecked one):
> `- [ ] TASK: <title>` then indented `context:` (comma paths), `gates:` (BE, FE, ingest, brain), `spec:`.
> Every task MUST declare gates — no judge, no run (fail-closed).
> The PM writes tasks; forge proposes branches; the PM reviews + merges. Never widen scope inside a task.

- [x] TASK: BE test chain must enforce types
  context: projects/shinrai/BE/package.json
  gates: BE
  spec: In projects/shinrai/BE/package.json, the "test" script runs the smoke suites via node --experimental-strip-types, which strips types without checking them — on 2026-06-11 a real TS2345 error hid while every smoke stayed green. Change ONLY the "test" script so it runs the existing "typecheck" script first and then the existing smoke chain unchanged (prepend "npm run typecheck && " to the current value). Do not modify any other script or field.

- [x] TASK: FE verdict badge shows trust score tooltip (shipped via P8·7 slice 1 — north hit its long-context limit, cycles 10-13)
  context: projects/shinrai/frontend/src/components/sources/SourcesPanel.tsx, projects/shinrai/frontend/src/app/(shell)/assistant/page.tsx#1-40, projects/shinrai/frontend/src/app/(shell)/assistant/page.tsx#60-90, projects/shinrai/frontend/src/app/(shell)/assistant/page.tsx#110-150, projects/shinrai/frontend/src/app/(shell)/assistant/page.tsx#265-286
  gates: FE
  spec: The citation_verification SSE event carries an optional numeric trust_score (0..1) alongside status, but the FE only stores the status string. In the assistant page SSE handler, also capture ev.trust_score (when it is a number) keyed by ref, store it next to the existing verifications state (extend the existing state shapes minimally — for example a parallel map of ref to number). Pass it into SourcesPanel and show it on the VerdictBadge as a native title tooltip formatted as a percentage (for example title="trust 87%") only when a score exists. Preserve all existing markup, classes, and behavior; TypeScript must stay strict-clean.

- [ ] TASK: brain search query guards with tests
  context: projects/shinrai/brain/shinrai_gbrain/server.py, projects/shinrai/brain/tests/test_server.py
  gates: brain
  spec: The POST /search endpoint should fail closed on malformed queries the way /index already guards chunks. Add validation: query must be a non-empty string after strip, and at most 2000 characters; violations raise the existing GuardRejection pattern with status 422 and bilingual EN+JA messages matching the file's existing style. Add pytest cases covering: empty string, whitespace-only, over-2000-chars, and a valid query still succeeding. Follow the existing test file's fixtures and patterns exactly. Do not change any other endpoint or behavior.

- [x] TASK: BE health endpoint reports version and commit
  context: projects/shinrai/BE/src/app.ts, projects/shinrai/BE/package.json
  gates: BE
  spec: The GET /health route is defined in projects/shinrai/BE/src/app.ts (around line 58) and currently returns {service, boot_marker}. Add two fields to that JSON response: "version" — read the BE package.json "version" value at module load using node createRequire (import { createRequire } from "node:module"; const require_ = createRequire(import.meta.url); const pkg = require_("../package.json")) — do NOT use a static JSON import; and "commit" — from the environment variable SHINRAI_GIT_COMMIT, omitting the field entirely when unset or empty (spread-conditional like ...(process.env.SHINRAI_GIT_COMMIT ? { commit: process.env.SHINRAI_GIT_COMMIT } : {})). Change nothing else in app.ts: keep every other route, field, and the boot marker exactly as-is.

- [ ] TASK: brain search results carry document title
  context: projects/shinrai/brain/shinrai_gbrain/server.py, projects/shinrai/brain/tests/test_search.py
  gates: brain
  spec: /search results return document_id but title is always "" (ChunkRow.title is never filled from the documents table). In the /search handler, join or look up each result's document title from the documents table and include it as a "title" field in the result dict (empty string when the document row is missing). Add a pytest asserting an indexed doc's title comes back in search results. Change nothing else.
