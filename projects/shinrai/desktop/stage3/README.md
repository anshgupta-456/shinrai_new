# Stage 3 — Process model + F9 local arbiter

**Authority:** `docs/architecture/desktop-runtime.md` §2 · §17 · §24 · §29  
**Brief:** `docs/implementation/spark-phase6-stage3-brief.md`  
**Venue:** laptop/desktop  
**Gate:** Cold start &lt;500 ms · kill recovery &lt;800 ms — **17/17 PASS** (`results/stage3-gate-win32-2026-08-03.json`)

```bash
cd projects/shinrai/desktop/stage3
npm install
npm run gate
```
