# Stage 9 — MCP broker + local servers + Spark remote plane

Authority: Desktop §14 · GPU OS §9 three-plane MCP · [inference topology](../../../../docs/implementation/inference-topology-server-local.md).

| Plane | Servers |
|---|---|
| **Local (laptop)** | filesystem · workspace · git · retrieval · context · calendar · email · plugin-bridge |
| **Remote (Spark / appliance)** | `spark-embed` · `spark-rerank` · `spark-doc-parse` (product Unlimited-OCR) · `spark-vision` · `spark-transcribe` · `spark-cad` · `spark-websearch` |

```bash
npm install
npm run gate
```

Gate proves: policy denial · 256 KiB caps · description-pin revocation · remote path reject · remote egress · B1 topology (`max_llm_residents=1`) · product OCR ≠ Spark `/v1/ocr`.

Hermetic gate uses mocks. Live:

| Env | Target |
|---|---|
| `SHINRAI_SPARK_URL` | Spark gateway (`/v1/embed`, `/v1/rerank`, `/v1/generate`) |
| `SIL_PRODUCT_OCR_URL` | Unlimited-OCR `/v1/parse` (doc-parse) |
| `SHINRAI_ASR_URL` | ASR transcribe |
| `SHINRAI_SEARXNG_URL` | optional websearch |

Laptop must **not** set `SHINRAI_FORCE_LOCAL_{GENIUS,OCR,EMBED}=1`.
