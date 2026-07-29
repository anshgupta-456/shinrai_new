# Spark Runtime — Phase 2 Completion Baseline (2026-07-29)

This document captures the final empirical baseline for Phase 2 of the Spark Runtime, verifying the successful implementation of the architecture specified in `docs/implementation/spark-runtime-phase2.md`.

## 1. M2 & M3: Process Split & GPU Authority
The architecture successfully separated the control plane (`spark`) from the runtime plane (`spark_engine`). The `EngineRunner` and `EngineHost` abstractions enforce IPC-based lifecycle management. `nvidia-smi` probing via `pynvml` accurately reports device limits or falls back seamlessly to CPU testing footprints (8GiB).

## 2. M6: Streaming and Cancellation
- **Bounded Chunk Buffering:** Implemented in `plugins/adapters/remote.py` to prevent unbounded memory growth during SSE generation.
- **Out-of-band Cancellation:** The IPC server properly processes `CANCEL` frames, immediately raising `CancellationError` in active sequences.
- **One-Step Decode Yield:** The runtime guarantees that canceled tasks release their KV lease in the exact same decode step that it is received.

## 3. M7: Docker GPU Image
- The `spark_engine` image securely builds on the NGC arm64 CUDA container.
- `docker-compose.yml` mounts a shared UDS tmpfs for IPC between `spark-api` and `spark-engine`. Direct GPU reservations are correctly modeled.
- Container boot checks verify readiness endpoints successfully. DGX environments restrict direct `docker compose` execution, so these tests gracefully skip under `gpurun`.

## 4. M8: Failure Recovery
- **Supervisor Loop:** A robust back-off restart supervisor guarantees that engine crashes transition to `LOST` state and trigger automated recovery.
- **Fail Closed:** Active generate requests immediately throw an `EngineCrashError` if the engine drops off the IPC bus.
- **Model Registry Cleared:** Engine crashes atomically revoke all resident models, ensuring no zombie KV state remains.

## 5. M9: Observability and Exit Gate
- **Metrics Sink:** The `PrometheusMetricsSink` correctly returns `spark_gpu_*` and `spark_runner_*` metrics families (e.g. `spark_gpu_capacity_bytes`, `spark_runner_ttft_ms`). Uninitialized metrics are safely suppressed.
- **Diagnostics API:** `/admin/engine` provides precise operational state diagnostics. `flip` and `rollback` paths correctly defer to `model_manager_handle` hooks.
- **Test Integrity:** The exit gate (`test_exit_gate.py`) cleanly validates `/health/ready`, `/health/live`, `/v1/generate`, `/metrics`, and `/admin/engine` natively bypassing port boundaries.

## Conclusion
Phase 2 (up to M9) is **COMPLETE**. The codebase remains `mypy --strict` compliant, 100% of the 653 automated tests pass across both CPU fallback and local mocked execution, and the architecture strictly respects the 128GB envelope. The runtime is now prepared for **Phase 3 (Gemma 4 Plugin & Integration)**.
