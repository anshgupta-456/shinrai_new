# Stage 1 — Storage foundation

**Authority:** `docs/architecture/desktop-runtime.md` §3, §5.4–5.5, §21.1, §29  
**Venue:** laptop/desktop (not H200/Spark)  
**Gate:** Restore a workspace from backup into a **new** id and pass invariants.

```bash
cd projects/shinrai/desktop/stage1
npm install
npm run gate
```

Uses a temp `SHINRAI_DATA_ROOT` for the gate so it never touches your real `%LOCALAPPDATA%\SHINRAI`.
