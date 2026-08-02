# Phase 4 progress — P4-M1 … P4-M10 (programme source-complete)

| Field | Value |
|---|---|
| Date | 2026-08-02 |
| Milestones | **P4-M1 … P4-M10 complete (source / hermetic exit)** |
| Package | `projects/shinrai/intelligence` (`shinrai-sil` **0.10.1**) |
| Spark tree | **unchanged** (`git` clean under `projects/spark`) |
| Next | ARB sign-off · optional H200 live Spark evidence · **no Phase 5 start** |
| Testing commands | [`spark-phase2-3-4-testing.md`](spark-phase2-3-4-testing.md) — full P2/P3/P4 ladders |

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
- Claiming Spark OCR == product OCR

## Phase 4 test inventory (hermetic modules)

All under `projects/shinrai/intelligence/tests/` — run via `bash scripts/ci_phase4_exit_gate.sh`:

- `analyze/test_analyzer.py`
- `intent/test_classifier.py`, `test_or_bias.py`, `test_api_security.py`
- `capabilities/test_registry.py`, `test_planner.py`, `test_product_filter.py`
- `plan/test_compiler_snapshots.py`, `test_no_digests.py`, `test_ocr_product_vs_spark.py`
- `context/test_budget_drop_order.py`, `test_citation_retention.py`, `test_fences.py`, `test_handler_wire.py`, `test_language.py`
- `exec/test_topo.py`, `test_retry.py`, `test_cancel.py`, `test_parallel.py`
- `tools/test_mint_not_send.py`, `test_product_walls.py`, `test_allowlist_escalation.py`
- `memory/test_namespace_isolation.py`, `test_summary_trigger.py`, `test_no_spark_persistence.py`
- `spark_client/test_client_mock.py`
- `api/test_runs.py`
- `eval/test_cpu_suite.py`, `test_citation_ladder.py`
- `exit_gate/test_response_builder.py`, `test_degrade_drills.py`

Copy-paste ladders for Phase 2 + 3 + 4 (including live H200): [`spark-phase2-3-4-testing.md`](spark-phase2-3-4-testing.md).
