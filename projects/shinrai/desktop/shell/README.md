# Desktop shell — picker · session restore · Core attach

Bounded product-shell wedge for [desktop-runtime §24.1](../../../docs/architecture/desktop-runtime.md):
cold start shows the **workspace picker** or **restores** the last workspace — no network on
the interactive path. Opens Stage-7 Core via keyBroker when a workspace is selected.

```bash
cd projects/shinrai/desktop/shell
npm run gate            # hermetic picker/restore/Core
npm run gate:electron   # BrowserWindow chrome (stage0 electron)
npm start               # interactive (set SHINRAI_SHELL_SHOW=1)
```

## Modules

| File | Role |
|---|---|
| `src/sessionState.js` | `ui-session.json` under `SHINRAI_DATA_ROOT` |
| `src/workspaceRegistry.js` | List workspaces from manifests (no SQLite) |
| `src/shellBoot.js` | `planBoot` → `restore` \| `picker` |
| `src/mainHost.js` | Snapshot + `openWorkspaceWithCore` |
| `src/electronMain.cjs` | BrowserWindow + IPC |
| `src/preload.cjs` | `window.shinraiShell` bridge |
| `renderer/picker.*` | DESIGN-LANGUAGE cream/ink/terracotta picker |

Edu⟂Corp: registry preserves `product` per workspace; Core spawn still ns-gated by keys.

## Phase 6 Wave 3 — Desktop Experience

Presentation surfaces (explorer · tabs · activity · notifications · history · settings · switcher)
live in sibling [`../experience/`](../experience/). Shell stays the picker/attach wedge; Experience
consumes Core REST/SSE only (`SHINRAI_DESKTOP_EXPERIENCE=1`). See `src/experienceAttach.js`.
