---
title: Spark Runtime — Phase 2 completion design (M0 · M4 · M5b · M6-real · M7 · M9-real)
description: The design for the milestones Phase 2 has left. Replacing the filler runner with a real engine behind an unchanged ABI, keeping model identity in the manifest rather than the code, measuring the KV coefficients, rebuilding the engine image on a correct base, and an exit gate that a placeholder cannot satisfy.
date: 2026-07-29
last_updated: 2026-07-29
---

# Spark Runtime — Phase 2 completion design

| Field | Value |
|---|---|
| Milestone | **Phase 2 completion.** M0, M4, M5b, real M6, M7 rebuild, real M9 exit gate |
| In scope | Engine selection · the first real runner · the Gemma 4 plugin manifest · measured KV coefficients · real streamed tokens · the arm64 CUDA image · the exit gate |
| Out of scope | Desktop · OCR · vision pipelines · embedding · reranker · Hermes · MCP · retrieval. Unchanged from Phase 2 |
| Baseline | 720 tests passing, `mypy --strict` clean on `src`, 8 import-linter contracts, device probe verified on an H200 under `gpurun` |
| Authority | [Architecture revision](../architecture/spark-architecture-revision-2026-07-27.md) > [feasibility review](../architecture/implementation-feasibility-review-2026-07-26.md) > [GPU OS](../architecture/spark-gpu-os.md) > [Phase 2 design](spark-runtime-phase2.md) |
| Blocked on | [M0](spark-m0-engine-selection.md) naming an engine in writing |

!!! danger "This is not a new phase. It is the part of Phase 2 that was declared done without being built"
    The [Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md) reports Phase 2
    **COMPLETE** and moves the Gemma 4 plugin to "Phase 3". The Phase 2 design places that plugin at
    **M4, inside Phase 2**, and makes it the milestone that proves *"a real model loads through an
    unchanged ABI"*. Renaming a skipped milestone into the next phase does not complete the current
    one. This document keeps the original numbering so the gap stays visible.

---

## 1. Where Phase 2 actually is

**Built and sound.** The ABI (M1), the process split (M2), the device probe and budget authority
(M3), the leak fix (M5a), the streaming and cancellation machinery (M6), the restart supervisor
(M8), metrics and diagnostics (M9). These are engine-agnostic, they are tested, and M0's answer
cannot invalidate them — which is why the design ordered them first.

**Not built.**

| Gap | Evidence |
|---|---|
| **No engine is selected** | Nothing in `src/` or `engine/` imports vLLM, llama.cpp or transformers. No document names one |
| **No model runs** | [`engine/runner.py:53`](../../projects/spark/engine/src/spark_engine/runner.py:53) cycles `FILLER = ("spark", "engine", "runner", "ok")` |
| **No Gemma 4 plugin** | `plugins/adapters/` holds `null.py` and `remote.py`. There is no manifest for any model anywhere in the tree |
| **The KV coefficients are solved, not measured** | [`kv_cost.py:38`](../../projects/spark/src/spark/memory/kv_cost.py:38) — `ANCHOR_*`, derived on paper |
| **The engine image has never been built** | [`engine/Dockerfile:1`](../../projects/spark/engine/Dockerfile:1) is `nvcr.io/nvidia/l4t-cuda:12.2.2` — the **Jetson** line, and a CUDA old enough to predate Blackwell. It cannot be right for `sm_121` |
| **The exit gate runs against filler** | `tests/integration/test_exit_gate.py` carries no `gpu` marker; it exercises the placeholder in-process |

**The honest summary:** Phase 2's engine-agnostic half is complete and now hardware-verified. Its
inference half does not exist.

---

## 2. The one architectural rule this phase must not break

M4's completion criteria include *"no model family name in either source root"*, enforced by
`tests/architecture/test_no_model_specific_logic.py`. That constraint is doing more work than it
appears to, and it shapes every decision below.

> **Gemma 4 is a YAML file, not a code path.**

The manifest schema already carries everything the model needs to declare:
`runner`, `runner_image`, `arch`, `compute`, `quantization`, `weight_bytes`, `kv_bytes_per_token`,
`kv_seq_const_bytes`, `global_layers`, `local_layers`, `n_kv_heads`, `head_dim`, `window`,
`forbidden_flags`, `max_context`, `modalities`, `languages`
([`models/manifest.py`](../../projects/spark/src/spark/models/manifest.py)). None of it needs a
branch in Python.

So M4 delivers a **manifest plus a generic engine adapter**, and the test of whether the boundary
was drawn correctly is stated as a completion criterion: *a second, non-Gemma manifest enables with
zero diff outside `/models`*. If enabling a second model requires touching source, M4 is not done
regardless of whether Gemma 4 answers.

---

## 3. M4 — the first real runner

### 3.1 What replaces the filler

`EngineRunner` currently owns both the ABI-facing lifecycle (load, charge KV, stream, release,
stats) and the token production. The lifecycle is correct and tested and **stays**. Only token
production is replaced, and it is replaced behind a Protocol so the substitution is testable
without a GPU:

```text
EngineRunner  (unchanged: lifecycle, KV charging, cancellation, terminal-chunk contract)
    └── TokenSource  (NEW Protocol — the only new GPU-adjacent surface)
            ├── FillerTokenSource      the current FILLER, retained for CPU tests
            └── OpenAICompatSource     boots an engine subprocess, streams over its HTTP API
```

**Why a subprocess behind an HTTP API rather than in-process bindings.** Both candidate engines
already ship a production-grade OpenAI-compatible server; `plugins/args.py` is already written to
boot them by argv. In-process bindings would put the engine's memory allocator inside the process
that also owns the budget ledger, and a crash in the former would take the latter with it — the
exact coupling the M2 process split exists to prevent. The cost is one hop over loopback inside the
engine container, which is not on the critical path for decode.

**The untestable-here surface should be one file of roughly 200–300 lines** — argv, boot, readiness,
stream, shut down. Everything above it is exercised against `FillerTokenSource` on any machine. If
it grows past that, the boundary was drawn in the wrong place; report the number rather than
absorbing it.

### 3.2 `plugins/args.py` is a sketch and must be finished

Both branches were written without ever booting an engine.

- **llama.cpp** omits every flag this project runs in production: `-ctk q8_0 -ctv q4_0`,
  `--jinja`, `--reasoning-format deepseek`, `-ngl`, `-c`, `--mmproj`. Without the reasoning format
  the server emits empty `content` and the model looks broken — a trap that has already cost this
  project two investigations.
- **vLLM** has never run. Its argv is a guess.
- **The forbidden-flags gate does not exist.** `forbidden_flags` is a manifest field that nothing
  reads. M4's criterion is that it *"refuses before any byte is reserved"* — so the check belongs at
  argv resolution, before the load path, and it must be mutation-proven.

Flag values come from M0's measurements. Do not invent them here.

### 3.3 Completion criteria (unchanged from the Phase 2 design)

- [ ] Gemma 4 int4 reaches `READY` and the alias flips
- [ ] All 19 conformance checks pass against the real runner
- [ ] The forbidden-flags gate refuses before any byte is reserved
- [ ] A second, non-Gemma manifest enables with **zero diff outside `/models`**
- [ ] No model family name in either source root

---

## 4. M5b — the coefficients become measurements

`sequence_bytes(spec, n) = n × kv_bytes_per_token + kv_seq_const_bytes` is the arithmetic the whole
budget rests on, and both terms are currently solved values.

M0 step 4 measures them. M5b's work is to **carry the measurement into the manifest and prove the
ledger tracks reality**:

- The measured `g` and `C` become manifest fields for the Gemma 4 plugin. They are per-model and
  per-KV-quantization data, so they belong in the manifest — not in `kv_cost.py`, whose anchors stay
  as what they are: test fixtures and sizing arithmetic.
- `adopt_kv_capacity` reconciles the configured ceiling against what the engine reports on load, and
  `kv_shortfall_ratio` reports the gap. Both already exist and are tested. M5b connects them to a
  real load.
- **The ledger-versus-device check:** after N requests, the budget's outstanding bytes and
  `nvidia-smi`'s reported usage agree within 5 %. A ledger that describes memory it did not allocate
  is the failure this milestone exists to detect.

Note that `g` and `C` are largely portable between the H200 and the target — they follow model
architecture and engine block granularity, not the card. Re-confirm on the DGX Spark; do not
re-derive.

---

## 5. M6-real — the same tests, a real source

M6's machinery is built: bounded chunk buffering, out-of-band `CANCEL` frames, cancellation checked
before the first chunk and before every chunk after it, and the invariant that **every stream ends
with a terminal chunk carrying a finish reason**. The tests for all of it pass against filler.

What is unproven is the property that only a real engine can demonstrate:

> **A cancelled request frees its KV within one decode step.**

Filler cannot show this, because filler holds no KV. This becomes a `@pytest.mark.gpu` test: start a
long generation, cancel mid-stream, and assert the engine's reported KV usage drops within one
decode interval. A client that disconnects must actually free device memory rather than merely stop
receiving tokens.

---

## 6. M7 — rebuild the engine image on a base that exists

[`engine/Dockerfile`](../../projects/spark/engine/Dockerfile) targets `nvcr.io/nvidia/l4t-cuda:12.2.2`.
That is the **Jetson / L4T** line, and CUDA 12.2 predates Blackwell — it is very unlikely to carry
`sm_121` at all. The image has never been built, so nothing has contradicted it.

The rework:

| Item | Requirement |
|---|---|
| **Base image** | An arm64 CUDA base whose toolkit actually supports `sm_121`. Confirm the compute capability the base ships against the driver on the target before building — this is an M0-b observation, not a guess to be made here |
| **Engine lock** | `engine/` has no `uv.lock`; the Dockerfile carries a comment admitting it. The engine distribution is not pure Python, so its lock must resolve for `linux-aarch64` and be verified on the box |
| **A second, x86 dev image** | So the container path can be exercised on the H200 at all. The arm64 image cannot be built or run there, and an untested container is how "it boots" becomes an assumption |
| **Compose** | Already models the UDS tmpfs and the GPU reservation correctly. Unchanged |

**The image builds on the target, not on the dev machine.** Do not attempt a local build, and do not
report one as done.

---

## 7. M9-real — an exit gate a placeholder cannot pass

The existing exit-gate tests are unmarked and run in-process against the filler runner. They check
that the endpoints answer. The design's gate asks for something a placeholder cannot fake, and the
distinction is the entire point of the milestone.

The gate, restated with the enforcement each clause needs:

> A `POST /v1/generate` from an authenticated desktop, against a **Gemma 4 int4 model resident on
> GPU**, traverses gateway → admission (priced two-term against the real manifest) → memory
> reservation (granted by the authority in the engine process) → queue → router → engine runner →
> **streamed tokens over SSE** → release, and returns **real generated text**.
>
> `GET /health/ready` reports ready. `GET /admin/gpu/memory` shows the ledger and the device within
> **5 %**. After N such requests, **outstanding leases and runner sequences are both zero without
> the TTL sweeper having fired**. SIGKILL the engine mid-stream: admission fails closed, the control
> plane stays live, restart completes and service resumes.
> `privacy_disk_writes_outside_tmpfs_total` is **0**.

Two mechanical requirements follow, and both are what separate this from the current test file:

1. **The gate is `@pytest.mark.gpu`** and runs on hardware. An exit gate that passes on a laptop is
   testing the wrong thing.
2. **"Real generated text" needs an assertion that filler fails.** Asserting non-empty output is not
   enough — `FILLER` is non-empty. Assert a property of generation: that the output is a coherent
   response to a known prompt, and that it differs across two different prompts. A placeholder
   produces the same four words regardless of input, and that is exactly the check.

---

## 8. Milestones, dependencies, and where each is verified

| M | Milestone | Depends on | Build | Verify on H200 | Verify on DGX Spark |
|---|---|---|---|---|---|
| **M0-a** | Engine selection — artifact, serving, KV, quality | — | — | ✅ **all of it** | re-confirm |
| **M0-b** | Platform — arm64 `sm_121`, TFLOPS, allocatable, swap | hardware | — | ❌ cannot | ✅ **required** |
| **M4** | First real runner + Gemma 4 manifest | M0-a | dev machine | ✅ load · conformance · flags gate | re-run conformance |
| **M5b** | Measured KV coefficients | M4 | dev machine | ✅ `g` and `C` · ledger vs `nvidia-smi` | re-confirm |
| **M6-real** | KV freed within one decode step | M5b | dev machine | ✅ | re-confirm |
| **M7** | arm64 CUDA image | M0-b, M4 | dev machine | ⚠️ x86 dev image only | ✅ **builds and boots only there** |
| **M9-real** | The exit gate | M6-real, M7 | dev machine | ⚠️ rehearsal | ✅ **the gate** |

**The critical path is M0-a.** It is a person on a box for two or three days, and everything else
waits behind it.

---

## 9. What must not regress

- 720 existing tests pass. `mypy --strict` clean on `src`. 8/8 import-linter contracts kept.
- `test_no_model_specific_logic.py` green across **both** distributions.
- The device probe still refuses to invent a device. `StaticDeviceProbe` stays awkward and explicit;
  no convenience fallback is added to make CI easier.
- The engine still owns the budget authority, and the control plane still cannot import
  `spark_engine`.
- **No user content in logs.** The prompt crosses the process boundary in exactly one frame and is
  logged on neither side. A real engine makes this a live concern for the first time — its own
  server will happily log requests, which is why `--disable-log-requests` and its llama.cpp
  equivalent are correctness controls here, not tidiness.

---

## Related

- [M0 — engine selection spike](spark-m0-engine-selection.md) — the blocker
- [Phase 2 design](spark-runtime-phase2.md) — Part I §1–28, Part II M0–M9
- [Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md) — read with §1 above in hand
- [Agent brief](spark-phase2-completion-agent-brief.md) — the executable prompt for this document
