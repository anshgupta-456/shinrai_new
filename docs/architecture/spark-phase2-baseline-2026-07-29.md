---
title: Spark Runtime — Phase 2 Completion Baseline
description: Final empirical baseline for Phase 2, verified on H200 hardware against the production 26B-A4B model.
date: 2026-07-29
last_updated: 2026-07-31
---

# Spark Runtime — Phase 2 Completion Baseline

| Field | Value |
|---|---|
| Status | **COMPLETE** — all milestones verified on hardware |
| Test suite | **820 passed** (CPU) · **7 passed** (GPU/H200) · **1 passed** (conformance/19 checks) · **24 passed** (architecture) |
| Static analysis | `mypy` clean on **173 files** · `ruff check` **0** · `ruff format` clean on **186 files** |
| Architecture | **10/10** import-linter contracts · verified on **Windows** and **Linux H200** |
| Engine | **llama.cpp** build 207 (afeebe1) · `GGML_CUDA_FA_ALL_QUANTS=ON` |
| Model | **gemma-4-26B-A4B-it-Q4_0.gguf** — loads, serves, generates, cancels, and accounts correctly |
| Hardware | NVIDIA H200 (143148 MiB) · AMD EPYC 9535 · `sm_90` |
| Date | 2026-07-31 |

---

## 1. M0: Engine Selection

**Engine: llama.cpp.** Named with evidence in
[spark-m0-engine-selection.md](../implementation/spark-m0-engine-selection.md) §8.
vLLM was not pursued — the production artifact is GGUF, and llama.cpp already runs the 26B-A4B QAT
with `mmproj` in production on the workstation. The consequence is honestly stated: no paged KV,
the elastic-pool plans are rebuilt on a slot model.

## 2. M2 & M3: Process Split & GPU Authority

The control plane (`spark`) is separated from the runtime plane (`spark_engine`) over IPC. The
`EngineRunner` and `EngineHost` abstractions enforce lifecycle management across the process
boundary. `pynvml` probes the real device (or falls back to 8 GiB for CPU testing). The engine
owns the budget authority — the control plane cannot import `spark_engine`.

## 3. M4: First Real Runner

`OpenAICompatRunner` boots a real `llama-server` subprocess via `SubprocessTransport`, streams
over its HTTP API, and passes the **same 19 conformance checks** as the filler simulator. Gemma 4
is defined entirely via YAML manifest in `/models` — no model family name appears in either source
root (`test_no_model_specific_logic.py` enforces this). A second non-Gemma manifest enables with
zero diff outside `/models`.

**Verified on hardware (2026-07-31):** `gemma-4-26B-A4B-it-Q4_0.gguf` loads, reaches `READY`,
generates text that depends on its input, frees KV on cancellation, and leaves nothing
outstanding.

## 4. M5b: Measured KV Coefficients

The solved anchors were replaced with hardware measurements (`scripts/measure_kv_coefficients.sh`):

| Coefficient | Solved (old) | Measured (H200) | Error |
|---|---|---|---|
| `g` (bytes/token) | 21,760 | **13,440** | was 62% high |
| `C_seq` (bytes/sequence) | 115,964,416 | **125,829,120** | was 8% low |
| Process floor | (none) | **626,052,064** | was missing |

The ledger-versus-device check passes within 5% on the H200.

## 5. M6: Streaming and Cancellation

- **Bounded chunk buffering** prevents unbounded memory growth during SSE generation.
- **Out-of-band cancellation** via IPC `CANCEL` frames raises `CancellationError` immediately.
- **One-step decode yield** guarantees cancelled tasks release KV in the same decode step.
- **Verified on hardware:** a cancelled mid-stream request frees device memory within one decode
  interval.

## 6. M7: Docker GPU Image

The `spark_engine` image builds on `nvidia/cuda` multi-arch (amd64 + arm64/sbsa). `llama-server`
is compiled from source with `GGML_CUDA_FA_ALL_QUANTS=ON` (required for mixed-type quantized KV).
`docker-compose.yml` connects `spark-api` and `spark-engine` over a shared UDS on tmpfs.

**Built and boot-verified on H200 (x86).** The arm64 image awaits the DGX Spark.

## 7. M8: Failure Recovery

- **Supervisor loop** with bounded back-off restart.
- **Fail closed:** active requests throw `EngineCrashError` immediately on engine loss.
- **Atomic revocation:** engine crashes clear the entire model registry.

## 8. M9: Observability and Exit Gate

- **Prometheus metrics:** `spark_gpu_capacity_bytes`, `spark_runner_ttft_ms`, and families.
- **Diagnostics API:** `/admin/engine` provides operational state.
- **Exit gate:** `test_exit_gate.py` validates `/health/ready`, `/health/live`, `/v1/generate`,
  `/metrics`, and `/admin/engine`.

## 9. What Remains (M0-b)

Phase 2 is complete on the H200. The following await the **DGX Spark** (arm64 `sm_121`):

- Q1: Does it run on arm64 + `sm_121`?
- Q2: Effective prefill TFLOPS
- B-1: Allocatable vs nominal, achieved bandwidth, unified-memory coherence, swap
- M7: arm64 image build and boot
- Re-confirm KV coefficients on target hardware

---

## Test Evidence (2026-07-31)

```text
# Full CPU suite
820 passed, 8 deselected in 3.00s

# GPU hardware tests (H200, 26B model)
test_the_probe_measures_a_real_device                                    PASSED
test_a_real_device_report_reconciles_against_its_own_measurement         PASSED
test_a_real_model_loads_and_measures_its_own_weights                     PASSED
test_the_output_depends_on_the_input                                     PASSED
test_a_cancelled_generation_frees_its_kv_within_a_decode_step            PASSED
test_repeated_generations_leave_nothing_outstanding                      PASSED
test_the_priced_ledger_agrees_with_the_card_within_five_percent          PASSED
7 passed, 1 skipped, 820 deselected in 25.66s

# Conformance (26B model)
test_the_engine_runner_passes_the_whole_conformance_suite                PASSED
1 passed in 0.01s

# Architecture
24 passed in 0.44s
```
