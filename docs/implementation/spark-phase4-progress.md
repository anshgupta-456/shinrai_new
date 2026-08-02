# Phase 4 progress — P4-M1 … P4-M10 (programme source-complete)

| Field | Value |
|---|---|
| Date | 2026-08-02 |
| Milestones | **P4-M1 … P4-M10 complete (source / hermetic exit)** |
| Package | `projects/shinrai/intelligence` (`shinrai-sil` **0.10.1**) |
| Spark tree | **unchanged** (`git` clean under `projects/spark`) |
| Next | ARB sign-off · optional H200 live Spark evidence · **no Phase 5 start** |

## P4-M10 Production Exit Gate

- Response Builder: `sil/response/builder.py` (token · citation · approval_draft · degraded · done)
- Frozen SSE event union: `sil/dto/events.py` (`SIL_EVENT_TYPES`)
- DegradedFlags DTO + soft-degrade on `degrade_alternate` (embed/rerank honesty)
- MetricsPort §23: `sil/observability/metrics.py` · tracing without raw prompts
- RetrievalPort production adapter: `sil/retrieval/adapter.py` (GBrain HTTP + lexical fail-soft)
- Handlers: `gbrain_search` · `gbrain_index_check` · `product_ocr` · `respond_stream`
- Exit scripts: `scripts/ci_phase4_exit_gate.{sh,py}`
- **OAD-P4-7:** SSE primary frozen for P4; gRPC dual-support **not** ratified this exit (deferred)
- Free-form LLM DAGs remain forbidden
- Moat: mint-only + land forbidden proven; Edu⊥Corp product wall proven

### Exit-gate cases (hermetic) — all PASS

| Case | Result |
|---|---|
| chat | completed · `chat.simple` |
| rag | completed · citation events |
| ocr (product) | completed · `product_ocr_stub` · not Spark OCR |
| search | completed · `search.federated_v1` |
| tool mint | draft_id + land blocked |
| Edu⊥Corp wall | education cannot mint corp email |
| degrade embed/rerank | soft-complete + flags |
| free-form blocked | `sil.plan.free_form_forbidden` |
| spark tree clean | True |

### Hardware note

Hermetic FakeSpark gate is **CI / source DoD**. Live H200 + `SIL_SPARK_BASE_URL` evidence remains an operator run on the WS appliance (optional `--live`); not claimed green in this ledger.

## Gates (local)

| Gate | Result |
|---|---|
| pytest | **128 passed** |
| mypy | clean |
| ruff | clean |
| import-linter | **15/15 kept** |
| `sil-eval run --profile cpu` | **PASS** |
| `ci_phase4_exit_gate.py` | **PASS** (hermetic) |

## Explicitly not started

- Phase 5 desktop-owns-state
- OAD-P4-4 free-form DAG enablement
- Spark source changes (forbidden)
- Claiming Spark OCR == product OCR
