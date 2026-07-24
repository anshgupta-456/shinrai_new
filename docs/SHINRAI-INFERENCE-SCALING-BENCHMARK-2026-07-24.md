# SHINRAI 20-User Inference Scaling Benchmark — 2026-07-24

## Decision

Deploy `llama.cpp-turboquant` with `-c 32768 -np 20 --cont-batching
--kv-unified -ctk turbo4 -ctv turbo4`.

This is the only tested configuration that preserves the exact production
Gemma 4 26B-A4B GGUF, multimodal projector, pinned Jinja template, and
configuration-bound artifact identity while proving 20 simultaneous execution
slots with no failed or timed-out requests.

vLLM is the performance target for a future native production checkpoint. It
cannot replace the currently admitted model because the measured checkpoint was
the separate native 12B evaluation artifact. TensorRT-LLM did not reach service
readiness with that weight-only compressed-tensors checkpoint.

## Measured results

All latency values cover three simultaneous 20-client waves after two warmups.
Each request used a synthetic 4,096-character EN/JA prompt and requested 128
output tokens. No tenant content was used or retained.

| Engine/profile | Artifact | Success | p95 TTFT | p95 end-to-end | Output tok/s | Peak VRAM |
|---|---|---:|---:|---:|---:|---:|
| llama.cpp `np2` baseline | Production 26B GGUF | 60/60 | 21.40 s | 22.57 s | 111.77 | 21,990 MiB |
| llama.cpp `np20-32k` | Production 26B GGUF | 60/60 | 38.14 s | 43.84 s | 79.82 | 20,076 MiB |
| vLLM 0.25.1 `12b-fp8-32k` | Native 12B qualification | 60/60 | 0.305 s | 2.52 s | 1,029.62 | 47,420 MiB |
| TensorRT-LLM 1.3.0rc16 | Native 12B qualification | Loader rejection | N/A | N/A | N/A | N/A |

The llama.cpp result trades single-request speed for a true 20-user execution
surface. The fair admission layer still limits per-principal and per-product
dominance, so 20 physical slots do not weaken fairness or cancellation.

The vLLM result demonstrates the value of continuous batching and paged KV on
Ada, but it used 96.5% of available VRAM and a different, product-unadmitted
12B artifact. Promotion requires a native production-quality checkpoint,
capability-suite acceptance, multimodal parity, and additional VRAM guard-band.

TensorRT-LLM recognized Gemma 4 and the checkpoint's W4 compressed-tensors
metadata. Its PyTorch backend then attempted to read an activation-quantization
strategy from a weight-only configuration where input activation quantization
is intentionally absent. The server exited before health; latency and
throughput are therefore unmeasurable rather than zero.

## Production contract

- GPU: NVIDIA RTX 6000 Ada, 49,140 MiB, driver 595.97, WSL2.
- Exact model: Gemma 4 26B-A4B Q4_0 GGUF plus pinned multimodal projector.
- Per-session context: 32,768 tokens.
- Aggregate execution context: 655,360 tokens.
- Parallel execution slots: 20.
- Batching: explicit continuous batching with unified Turbo4 KV.
- Restart policy: `unless-stopped`; health-gated startup remains mandatory.
- Artifact digest:
  `sha256:317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000`.

Raw sealed WS evidence is under
`/home/dev/.shinrai/benchmarks/inference-scaling/20260724T043359Z`. The
machine-readable comparison is committed at
`deploy/llm-stack/evaluations/inference-concurrency-2026-07-24.json`.

## Reproduction and safety

The benchmark runners accept only reviewed profiles, loopback endpoints,
attested images, and attested model paths. They stop only the named generation
container, preserve product and retrieval isolation, and invoke the canonical
production controller from an exit trap after success, startup failure, or
interruption. Each production restoration re-hashes the live model files,
recreates retrieval services, and mints a fresh Ed25519 runtime attestation.

The engine behavior used here follows the official server contracts:

- llama.cpp server supports parallel decoding, continuous batching, unified KV,
  slots, and metrics.
- vLLM supports Gemma 4 and continuous scheduling, subject to the selected
  attention backend and model checkpoint.
- TensorRT-LLM 1.3 prerelease adds Gemma 4 support, but checkpoint-format
  compatibility remains release- and quantization-specific.
