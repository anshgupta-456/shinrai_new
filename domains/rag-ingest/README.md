# RAG And Ingest

Owns local knowledge ingestion, GBrain search, ASR, citation evidence, bbox/text
provenance, and namespace-gated memory.

## Current Entry Points

- `gbrain` -> `projects/shinrai/brain`
- `ingest` -> `projects/shinrai/ingest`
- `asr` -> `projects/shinrai/asr`

## Responsibilities

- Keep document and memory retrieval local, namespace-gated, and citeable.
- Preserve deterministic evidence coordinates and source spans.
- Keep ASR/ingest fail-soft without pretending extraction succeeded.

## Required Proof

- `uv run pytest -q` in changed Python sidecars.
- GBrain search and citation smoke for retrieval changes.
- No runtime cloud egress for tenant documents, audio, OCR, embeddings, or
  rerank.
