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

- [ ] TASK: BE health endpoint reports version and commit
  context: projects/shinrai/BE/src/server.ts, projects/shinrai/BE/package.json
  gates: BE
  spec: The GET /health response currently returns only {service, boot_marker}. Add two fields: "version" read from the BE package.json "version" field (import or require the JSON at module load — match the project's existing import style), and "commit" read from the optional environment variable SHINRAI_GIT_COMMIT (omit the field entirely when the variable is unset or empty). Do not change the existing fields, the route path, or anything else in server.ts. Keep the endpoint unauthenticated and synchronous.

- [ ] TASK: FE verdict badge shows trust score tooltip
  context: projects/shinrai/frontend/src/components/sources/SourcesPanel.tsx, projects/shinrai/frontend/src/app/(shell)/assistant/page.tsx
  gates: FE
  spec: The citation_verification SSE event carries an optional numeric trust_score (0..1) alongside status, but the FE only stores the status string. In the assistant page SSE handler, also capture ev.trust_score (when it is a number) keyed by ref, store it next to the existing verifications state (extend the existing state shapes minimally — for example a parallel map of ref to number). Pass it into SourcesPanel and show it on the VerdictBadge as a native title tooltip formatted as a percentage (for example title="trust 87%") only when a score exists. Preserve all existing markup, classes, and behavior; TypeScript must stay strict-clean.

- [ ] TASK: brain search query guards with tests
  context: projects/shinrai/brain/shinrai_gbrain/server.py, projects/shinrai/brain/tests/test_server.py
  gates: brain
  spec: The POST /search endpoint should fail closed on malformed queries the way /index already guards chunks. Add validation: query must be a non-empty string after strip, and at most 2000 characters; violations raise the existing GuardRejection pattern with status 422 and bilingual EN+JA messages matching the file's existing style. Add pytest cases covering: empty string, whitespace-only, over-2000-chars, and a valid query still succeeding. Follow the existing test file's fixtures and patterns exactly. Do not change any other endpoint or behavior.
