# Ingest sidecar (`shinrai_ingest`) — :8209

The **bbox TRUST spine**: turns uploads into page-spanned, char-offset chunks + tables +
regions, each carrying **canonical bboxes** (PDF points, top-left origin) so the FE can
draw citation rectangles. Stateless. **Never embeds, never writes the brain, never
egresses** — the BE owns persistence and embedding.

- **Endpoints:** `POST /ingest` (the frozen contract), `POST /render` (page→PNG +
  `X-Page-*-Pts` headers), `POST /preview`, `POST /chunk-markdown` (VLM markdown →
  chunks), `GET /health`.
- **Lanes:** LiteParse 2.0.7 text+OCR (dpi 300, JA) · ODL 2.4.7 tables (opt-in
  `SHINRAI_LAYOUT_MODE=odl`, bounded subprocess, fail-soft) · pure-stdlib `<PAGE>`
  markdown splitting.
- **Guards (fail-closed):** ns required (422), 20 MB (413), zip-bomb (413), forbidden
  vector exts (415), 50 MPix budget, scan-without-OCR → 503.
- **Chunker:** verbatim internal-rag port — max_chars 1000, overlap 200, JA sentence
  split; embed `content`, cite `primary_content`. Do not diverge.
- **Run:** `uv sync && uv run uvicorn shinrai_ingest.server:app --port 8209`
  (+ `SHINRAI_OCR_URL` for scans). **Tests:** `uv run pytest` — includes the contract
  snapshot, banned-deps AST gate, and golden bbox overlays.

Companion services in this tree: `ocr-server/` (PaddleOCR, :8829, CPU, models baked at
build) and `unlimited-ocr/` (baidu 3B VLM, :9010, GPU, separate image — the only place
AGPL PyMuPDF is allowed).

Docs: [architecture/ingest](../../../docs/architecture/ingest.md) ·
[api/ingest](../../../docs/api/ingest.md) ·
[pipelines/ingest](../../../docs/pipelines/ingest.md) ·
[services/ocr](../../../docs/services/ocr.md)
