# Phase 4 progress — P4-M1 … P4-M10 (programme source-complete)

| Field | Value |
|---|---|
| Date | 2026-08-02 |
| Milestones | **P4-M1 … P4-M10 complete (source / hermetic exit)** |
| Package | `projects/shinrai/intelligence` (`shinrai-sil` **0.10.1**) |
| Spark tree | **unchanged** for SIL programme (no scheduler/ABI edits required for exit) |
| ARB | **SIGNED B — APPROVE with conditions** — [sil-phase4-exit-arb-2026-08-02](../architecture/sil-phase4-exit-arb-2026-08-02.md) |
| Condition | §4 non-claims → Phase 5 tracked responsibilities — [sil-phase5-entry-conditions-2026-08-02](../architecture/sil-phase5-entry-conditions-2026-08-02.md) |
| Next | [spark-future-roadmap-2026-08-02](spark-future-roadmap-2026-08-02.md) · start **P5-M1** |
| Testing commands | [`spark-phase2-3-4-testing.md`](spark-phase2-3-4-testing.md) — full P2/P3/P4 ladders |

## P4-M10 Production Exit Gate

- Response Builder: `sil/response/builder.py` (token · citation · approval_draft · degraded · done)
- Frozen SSE event union: `sil/dto/events.py` (`SIL_EVENT_TYPES`)
- DegradedFlags DTO + soft-degrade on `degrade_alternate` (embed/rerank honesty; upstream chunks preserved on rerank soft-fail)
- MetricsPort §23: `sil/observability/metrics.py` · tracing without raw prompts
- RetrievalPort production adapter: `sil/retrieval/adapter.py` (GBrain HTTP + lexical fail-soft)
- Handlers: `gbrain_search` · `gbrain_index_check` · `product_ocr` · `respond_stream`
- Exit scripts: `scripts/ci_phase4_exit_gate.{sh,py}`
- **OAD-P4-7:** SSE primary frozen for P4; gRPC dual-support **not** ratified this exit (deferred)
- Free-form LLM DAGs remain forbidden
- Moat: mint-only + land forbidden proven; Edu⊥Corp product wall proven
- Intent: PDF + extract/scan/ocr → `ocr_workflow` (product OCR), not image-only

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
| spark tree clean | skipped on nested H200 layout when `projects/spark` path absent; hermetic `"ok": true` |

### Hardware evidence (H200) — recorded 2026-08-02

Hermetic FakeSpark remains **CI / source DoD**. Live null-probe orchestration on H200 is **proven** (not Gemma quality):

| Smoke | Result |
|---|---|
| Spark SSE `genius` (null-probe) | streamed |
| SIL chat | `completed` · `chat.simple` |
| SIL search | `completed` · `search.federated_v1` |
| SIL OCR (PDF + extract) | `completed` · `ocr.extract_v1` · `ocr_workflow` |
| `sil-eval --profile gpu_spark` | PASS |

## Gates

| Gate | Result |
|---|---|
| pytest | **130 passed** |
| mypy | clean |
| ruff | clean |
| import-linter | **15/15 kept** |
| `sil-eval run --profile cpu` | **PASS** |
| `ci_phase4_exit_gate.py` | **PASS** (hermetic) |
| Exit ARB packet | **SIGNED B** — conditions → Phase 5 |

## Explicitly not started (Decision B carry-forward → Phase 5)

These are **accepted as incomplete** for Phase 4 and **must** be tracked in Phase 5
([sil-phase5-entry-conditions-2026-08-02](../architecture/sil-phase5-entry-conditions-2026-08-02.md)):

- Phase 5 desktop-owns-state (**P5-C6** — programme core; brief may now open)
- OAD-P4-4 free-form DAG enablement (**P5-C5**)
- Claiming Spark OCR == product OCR (**P5-C4** — remains forbidden by default)
- Real Gemma answers / resident embed+rerank / real product OCR (**P5-C1…C3**)
- Full Hermes strangler cutover (**P5-C7**)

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

ARB exit packet: [`sil-phase4-exit-arb-2026-08-02.md`](../architecture/sil-phase4-exit-arb-2026-08-02.md) (**SIGNED B**).  
Phase 5 entry conditions: [`sil-phase5-entry-conditions-2026-08-02.md`](../architecture/sil-phase5-entry-conditions-2026-08-02.md).
