# Factory Model Pool: 10 Complex PDFs

Date: 2026-07-10

Dataset: `/mnt/e/ai/datasets/factory/ai-test-data`

The corpus contains 69 files: 30 easy, 26 standard, 12 complex, and 1 guide.
This run uses the first 10 complex samples in manifest order. The workstation
reports are stored at:

- `/mnt/e/ai/datasets/factory/model-pool-10/gemma12b.json`
- `/mnt/e/ai/datasets/factory/model-pool-10/supernova7b.json`
- `/mnt/e/ai/datasets/factory/model-pool-10/gemma26b.json`

## Measured results

| Model | Samples | Endpoint availability | Ready in model-layer gate | Mean latency | Mean verify score |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 12B native vision | 10 | 10/10 | 0/10 | 18.65 s | 0.635 |
| SenseNova-Vision 7B MoT | 10 | 0/10 | 0/10 | n/a | n/a |
| Gemma 4 26B-A4B | 10 | 10/10 | 0/10 | 10.32 s | 0.760 |

The 7B lane was exercised against all 10 samples and returned explicit
`unavailable` results because no `:8012` server or local weights were present.
It was not silently replaced by another model. SenseNova remains an evaluation
lane until the commercial license is recorded.

## Routing decision

1. Pipeline A and all-page document evidence run first.
2. Normal production extraction uses the resident Qwen vision worker where it
   is available, with the resident Gemma 26B as the deep verifier and fallback.
3. The experimental complex evaluation pool is sequential:
   `Gemma 12B -> SenseNova 7B (if licensed and available) -> Gemma 26B`.
4. No model is allowed to mark a job quote-ready. Deterministic verification,
   CAD compilation, drawing QA, and human clarification remain authoritative.
5. `ops/ws-factory-model-pool.sh` owns exclusive GPU model switching and
   restores the product stack after evaluation commands.

## Interpretation

This is a visual extraction comparison. The runner uses the same rendered
pages, SketchIR parser, and verifier for each model. `ready=0` means the
candidate was not manufacturing-ready under that conservative model-layer
gate; it does not mean the deterministic CAD pipeline cannot compile a
confirmed operator-corrected result. The 26B result is the current winner on
speed and verify score among the available models, but the corpus still needs
human clarification for complex drawing ambiguity.

## Verification state

- Production stack restored after the run.
- `:8003` Gemma genius healthy and multimodal.
- `:8004` Qwopus fast lane healthy.
- `:8009` Qwen vision healthy and multimodal.
- Factory `:8420/health`, core BE `:3001/health`, embed `:8220/health`, and
  rerank `:8221/health` returned success.
