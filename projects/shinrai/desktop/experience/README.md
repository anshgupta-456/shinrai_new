# Phase 6 Wave 3 — Desktop Experience

**Presentation layer only.** Desktop consumes Core REST / SSE. It does not become a runtime.

Authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Workspace Runtime SoR (frozen) · Desktop Runtime Architecture · Phase 6 plan.

```text
Desktop → Core REST/SSE → Workspace Runtime → Pipeline → Recipe → Tool → ToolPort → SIL → Spark
```

## Owns (desktop chrome only)

- Window layout · tabs · recent UI state · notifications · history · preferences · workspace switcher

## Does NOT own / must never do

Inference · Git · filesystem explore · process spawn · Spark/SIL calls · WR mutation · scheduler · execution engine

## Flag

`SHINRAI_DESKTOP_EXPERIENCE=1` enables the experience surface in the product shell.

## Verify

```bash
npm test
npm run gate
```
