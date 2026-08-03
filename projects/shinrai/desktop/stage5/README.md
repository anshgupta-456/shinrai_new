# Stage 5 — Index + retrieval

**Authority:** `docs/architecture/desktop-runtime.md` §8 · §9 · §29  
**Brief:** `docs/implementation/spark-phase6-stage5-brief.md`  
**Gate:** Sudachi · FTS/RRF · quality (verify/cite/Recall@5/MRR/support) · DT-2 · 500k — **50/50 PASS**  
**Electron:** `npm run gate:electron-compact` — utilityProcess compact CoW

```bash
cd projects/shinrai/desktop/stage5
npm install
npm run gate
npm run gate:electron-compact   # needs stage0 electron install
```

**Quality:** local sufficiency + evidence verify + citation validation + evidence snapshots; shared corpus fixture (14 chunks); labeled eval **n=16** — Recall@5 **0.875** · MRR@5 **0.844** · P@1 **0.813** · evidence↔gold support **0.875**. Spark verify/synth remains the production answer-accuracy path (>31.3%).

**text_reports slice (offline):** `npm run gate:text-reports` — 20 docs / 60 extractive Qs from `evaluation/datasets/text_reports` (no WS). Latest: doc Recall@5 **0.917** · MRR **0.862** · support **0.85**.