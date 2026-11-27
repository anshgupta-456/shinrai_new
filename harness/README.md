# harness/ — a copy of the SHINRAI gateway package from SHINRAI-HARNESS

`shinrai-gateway/` is a copy, kept here so it is backed up with the rest of SHINRAI. It is NOT built from here: the
gateway is a package of the SHINRAI-HARNESS monorepo and builds only inside it
(`SHINRAI-HARNESS/backend/packages/shinrai/gateway`), which is the copy the box's harness build uses.

- What it is: the agent runtime that serves Core's runtime contract (`POST /v1/runs` + SSE, `/stop`, `/approval`,
  `/clarify`, `/health`) for Corporate (box :8811) and Factory (box :8815). See `docs/HARNESS-RUNTIME.md`.
- `shinrai-gateway/harness-tsconfig.patch`: the two tsconfig lines SHINRAI-HARNESS needs to build and type-check the
  package (apply in SHINRAI-HARNESS with `git apply`).
- Copied 2026-11-27. When the package changes in SHINRAI-HARNESS, copy it here again (no `node_modules`, no `dist`).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
