# Stage 4 — Documents, ingest, watcher, F5 leases

**Authority:** `docs/architecture/desktop-runtime.md` §6 · §7 · §29  
**Brief:** `docs/implementation/spark-phase6-stage4-brief.md`  
**Venue:** laptop/desktop  
**Gate:** 2000 pages · three mid-run kills · finish correct  

```bash
cd projects/shinrai/desktop/stage4
npm install
npm run gate
```

## Server-compute vertical slice

Laptop stores blobs + `index.db` + vectors. Server runs Unlimited-OCR + Spark embed.

```bash
npm run gate:slice
# live (optional):
#   SIL_PRODUCT_OCR_URL=http://127.0.0.1:9010/v1/parse \
#   SHINRAI_SPARK_URL=http://127.0.0.1:8900 \
#   npm run gate:slice
```

- `src/sparkExtract.js` — product OCR multipart (never Spark `/v1/ocr`)
- `src/sparkEmbed.js` — Spark alias `embed` → local float32[1024]
- `IngestService({ serverCompute: true })` + `tickAsync()`
