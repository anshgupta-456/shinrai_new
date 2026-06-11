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
