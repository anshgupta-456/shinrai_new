---
title: Spark Runtime — Phase 2 completion design (M0 · M4 · M5b · M6-real · M7 · M9-real)
description: The design for the milestones Phase 2 has left. Replacing the filler runner with a real engine behind an unchanged ABI, keeping model identity in the manifest rather than the code, measuring the KV coefficients, rebuilding the engine image on a correct base, and an exit gate that a placeholder cannot satisfy.
date: 2026-07-29
last_updated: 2026-07-30
---

# Spark Runtime — Phase 2 completion design

| Field | Value |
|---|---|
| Milestone | **Phase 2 completion.** ✅ M0 · ✅ M4 · ✅ M6-real · M5b · M7 arm64 · M9 exit gate |
| In scope | Engine selection · the first real runner · the Gemma 4 plugin manifest · measured KV coefficients · real streamed tokens · the arm64 CUDA image · the exit gate |
| Out of scope | Desktop · OCR · vision pipelines · embedding · reranker · Hermes · MCP · retrieval. Unchanged from Phase 2 |
| Baseline (2026-07-30) | **815 tests** passing · `mypy` clean on **all 173 files** (not just `src`) · `ruff check` **0** · `ruff format` clean on 186 files · **10/10** import-linter contracts · verified on **both** Windows and the Linux H200 · engine image builds and boots · **M4 built and wired** |
| Authority | [Architecture revision](../architecture/spark-architecture-revision-2026-07-27.md) > [feasibility review](../architecture/implementation-feasibility-review-2026-07-26.md) > [GPU OS](../architecture/spark-gpu-os.md) > [Phase 2 design](spark-runtime-phase2.md) |
| Blocked on | **Hardware only.** M0 named the engine and M4 is built, wired and conformance-tested; what remains is executing it against real weights on a real device |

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

### 1.1 Closed since this document was written (2026-07-29 → 07-30)

An audit of the "complete" claim found defects beyond the missing milestones. These are fixed,
source-verified against the gates in the header, and **not deployed**:

| Was | Now |
|---|---|
| **The GPU path was unreachable in every profile.** No profile set `[engine]`, so `mode` defaulted to `LOCAL` → `InMemoryBudgetManager` + `NullRunnerFactory`. Production compose ran Phase 1 behaviour | Production compose sets `remote`; the dev overlay pins `local` explicitly (it is the GPU-less combination `test_compose_runtime_boots.py` asserts) |
| **The containerised engine could not start.** `SPARK_ENGINE_ADDRESS` is set only by the supervisor when it spawns a child, but compose ran the engine as a peer service and set nothing → `RuntimeError` at boot, while the API spawned a second, GPU-less engine | New `EngineLaunch.SPAWN`/`ATTACH` splits *is there an engine* from *who starts it*. §15.4 of the Phase 2 design asserted both halves of a contradiction; see §6.5 |
| **Manifest `forbidden_flags` were silently ignored.** The gate read `ManagerPolicy.forbidden_flags` only; the manifest field documented itself as "Enforced at load" and was not. Invisible because the one fixture and the global default named the same flag | Gate checks the union. Regression test asserts refusal **before** any byte is reserved — on the old code the model was refused *late*, by reconciliation, after weights were reserved |
| **`args.py` was a sketch.** No `-ctk`/`-ctv`/`-fa`/`-ngl`/`--jinja`/`--reasoning-format`; the FA/KV lesson lived only in docs | Full production argv, 16 tests pinning each flag to the failure it prevents. Context arithmetic (`-c` = per-session × slots) tested both ways |
| **`LLAMA_CPP_REF=b3999`** — a 2024-era tag matching none of the recorded evidence, predating Gemma 4 | Pinned to the verified commit; clone strategy changed to a blobless partial clone because `--branch` cannot take a SHA. Commit baked into the image at `/opt/llama.cpp/commit` |
| **The engine image had never been built and had no engine in it** | Multi-arch `nvidia/cuda` base, `llama-server` compiled with `GGML_CUDA_FA_ALL_QUANTS=ON`, `SPARK_CUDA_SM` build arg. See §6 |
| **One budget, two machines — and the engine derived a third.** `base.toml` describes a 112 GB DGX Spark; `reconcile()` refuses only a *smaller* device so the ~150 GB H200 booted with ~38 GB unused. Worse, the engine — the actual budget authority — ignored config entirely and scaled hardcoded fractions, logging `reserve=8.1 GB / kv_pool=80.5 GB` where the documented override said 6 / 90 | `SPARK_ENGINE_RESERVE_BYTES` / `SPARK_ENGINE_KV_POOL_BYTES` let the authority be **told** its budget, restoring the stated-not-derived doctrine; both-or-neither, validated, fail-closed. `engine_budget_resolved` logs `pool_source` so the fallback is never invisible, and `engine_reconciled` logs measured/configured/unbudgeted. 9 tests, incl. the real H200 byte values |
| **M4 was never built: the runner emitted four hardcoded words and no manifest existed.** | **Built and wired.** `OpenAICompatRunner` is a *peer* of the simulator — the ABI is the seam — and it passes the **same 19 conformance checks**. `SubprocessTransport` drives a real `llama-server`. Two manifests ship in `models/`, and both reach `READY` through the real `ModelManager` |
| **`LoadProfile` could not describe a model to an out-of-process runner.** It carried the digest, context ceiling, KV grant, lease, fence and argv — but not `runner_kind`, `modalities` or the KV coefficients. The engine could only have invented them, and an invented `runner_kind` would then be checked against the manifest by a reconciler with no way to know it was a guess | Additive ABI change: the manifest projection is resolved once by the manager and carried across the wire, exactly as `engine_args` already was. The factory **refuses** rather than defaults when it is absent — a missing KV coefficient would price sequences with arithmetic that differs from what admission reserved against |
| **A failed load said nothing about why.** `LoadError.code` is a stable identifier and never a formatted message — right for the ABI, useless for an operator: the first real bring-up reported `code='TransportError'` and not one word about the cause, which existed exactly once, in an exception that was then discarded | The detail is logged before it is narrowed (`engine_load_failed` with `detail` and `argv_head`). The ABI code is unchanged |
| **`args.py` emits a bare `llama-server` and relies on `PATH`** — correct in the container, which installs it at `/opt/llama.cpp/bin`; wrong on a host where it was built into a checkout, where the spawn fails in under a second | Left as-is: `PATH` is the right production contract for a containerised deployment, and a host path in the resolver would be worse. The hardware gate resolves the binary and substitutes **argv[0] only**, so every production flag is still exercised |
| A `type: ignore[code] — prose` convention that **voided its own suppression** (mypy needs the comment to end or be followed by `#`), 5 instances | Fixed; `mypy` is clean across all 173 files, on Windows **and** Linux — see the `unused-ignore` note in the brief for why that needed a second code |

### 1.2 Still not built

**Everything that can be built on a machine without a GPU is built.** What remains needs
hardware, and the distinction between the two is now sharp enough to state per item.

### The runtime generates real tokens (H200, 2026-07-30)

**All four hardware gates pass.** `tests/gpu/test_real_model.py`, against a real `llama-server`
with real weights:

```text
test_the_probe_measures_a_real_device                            PASSED
test_a_real_device_report_reconciles_against_its_own_measurement PASSED
test_a_real_model_loads_and_measures_its_own_weights             PASSED
test_the_output_depends_on_the_input                             PASSED
test_a_cancelled_generation_frees_its_kv_within_a_decode_step    PASSED
test_repeated_generations_leave_nothing_outstanding              PASSED
6 passed, 1 skipped, 815 deselected in 17.14s
```

The second of those is the one that counts. `EngineRunner` cycles four constant words and passes
all 19 conformance checks, so any gate satisfied by non-empty output is satisfied by a
placeholder. **Two prompts producing two different completions is what a constant cannot fake** —
so the whole path is real: spawn → readiness → generation → cancellation → accounting.

**Re-run against the product model — `gemma-4-26B-A4B-it-Q4_0.gguf` — all six pass again**
(18.77 s). That closes M4's last criterion: the model the manifest actually commits to loads,
serves, generates text that depends on its input, frees KV on cancellation, and leaves nothing
outstanding.

Two things the 26B run confirmed beyond the E4B one. It is a **MoE**, and this project's notes
record conda-forge llama.cpp crashing on Gemma-4 MoE with a scheduler assert — so the
source-built binary the image compiles is re-confirmed on the larger model. And a ~15 GB cold
load cleared the readiness poll without approaching the ten-minute ceiling.

!!! note "The load test was weaker than its name until this run"
    `test_a_real_model_loads_and_measures_its_own_weights` asserted that a load *succeeded* and
    never checked the measurement its docstring is about. Re-reading it against the 26B result
    exposed that. It now asserts the reported footprint equals the artefact on disk, observed
    through the public ABI (`bandwidth_bytes_per_step` is `kv_used + actual_bytes`, and
    `kv_used` is zero on a fresh load). A green test whose name overstates it is the same class
    of problem as a placeholder that passes a conformance suite.

To reproduce:

```bash
uv sync --package spark-engine --extra gpu       # `uv sync --locked` removes it
SPARKGATE_MODEL_GGUF=<a path that exists> gpurun uv run pytest -m gpu -v
```

| Gap | What it needs | State |
|---|---|---|
| ~~No model has ever been generated from~~ | — | ✅ **CLOSED.** Real generation verified on hardware; output depends on input |
| ~~KV freed within a decode step (M6-real)~~ | — | ✅ **CLOSED.** Cancelled mid-stream, occupancy returns to zero on release with no clock advanced |
| ~~Nothing outstanding after N requests (M9)~~ | — | ✅ **CLOSED.** Five generations, leases and sequences both zero the instant the last stream closed |
| ~~The gates have not run against the 26B-A4B~~ | — | ✅ **CLOSED.** All six pass against `gemma-4-26B-A4B-it-Q4_0.gguf`. **M4 is complete** |
| ~~The manifest's `weight_bytes` is still a solved anchor~~ | — | ✅ **CLOSED (2026-07-30).** `14618145824`, the artefact's own size, with its sha256 recorded alongside. The solved `15032385536` was 2.76 % high — *inside* the 5 % reconciliation tolerance, so it would have passed silently |
| ~~The KV coefficients are solved, not measured~~ | — | ✅ **CLOSED (2026-07-31).** `g = 13440`, `C_seq = 125829120`, weighed on the H200 by `scripts/measure_kv_coefficients.sh` under the production `-fa on -ctk q8_0 -ctv q4_0`. See §4.1 |
| ~~The `iswa` geometry has never been read off the artefact~~ | — | ✅ **CLOSED (2026-07-31),** and it was wrong in every field: the manifest described a uniform 62-layer, 8-head, 128-dim model against a 30-layer artefact whose local and global layers differ in both kv-head count and head dimension. See §4.1 |
| **The in-process exit gate still runs against filler** | A real model at `READY` | `tests/integration/test_exit_gate.py` is unmarked and exercises the placeholder. The `gpu` gates above cover the same properties against a real engine; folding them together is a tidy-up, not a gap |
| **`llama-server` has never run with a driver present** | CDI injection, or the DGX Spark | The image builds and the engine boots inside it, but rootless `podman` on the H200 gives a container no device |
| **M0-b is untouched** | The DGX Spark | arm64 `sm_121`, prefill TFLOPS, allocatable-vs-nominal, unified-memory coherence, swap state |

!!! warning "A skipped hardware gate must never read as a pass"
    The gate variable is `SPARKGATE_MODEL_GGUF`, deliberately **not** `SPARK_`-prefixed. The
    suite's autouse hermeticity fixture strips every `SPARK_*` variable so a developer's shell
    cannot change what CI sees — a rule worth keeping — and it silently ate the first version of
    this flag: the tests skipped saying "unset" while the shell had plainly set it. The name was
    moved out of the fixture's reach rather than the fixture weakened, and the skip message now
    distinguishes "no variable" from "that file does not exist".

**The honest summary, updated:** Phase 2's engine-agnostic half is complete and
hardware-verified. **Its inference half now generates real tokens on real hardware** — spawn,
readiness, streaming, cancellation and accounting all verified end to end against a live
`llama-server`.

What remains is not construction. **M5b's measurement is done** (§4.1): the coefficients, the
weights and the layer geometry are all read off the served artefact, and every one of the three
turned out to differ from the solved value it replaced. What is left is **running the gates**,
including the new ledger-versus-device one, and the platform questions only the DGX Spark can
answer.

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

**Where the model-specific data actually crosses into the engine process, confirmed by reading the
wire contract rather than assumed:** `LoadProfile.engine_args`
([`interfaces/runner.py:167`](../../projects/spark/src/spark/interfaces/runner.py:167)) is *"the
resolved engine invocation, already checked against `policy.forbidden_flags`"* — a plain
`tuple[str, ...]`, not a mapping, because argv order is meaningful and a bare flag like
`--swa-full` has nowhere to live in a mapping. This settles a question the earlier draft of this
design left open: the control plane (`spark.plugins.args`, which resolves the manifest into argv)
and the engine (`spark_engine`) cannot import each other's argv logic — the import-linter contract
forbids `spark_engine` from reaching `spark.plugins` or `spark.models` at all. So the control plane
resolves the manifest into an opaque argv tuple once, gates it against `forbidden_flags`, and hands
it across the wire in the `LOAD` frame; the engine's job is only to execute the tuple it was given
and manage the child process. **This is also why the engine image needs the compiled inference
binary and nothing that parses a manifest** — confirmed against the current image in §6, which had
neither.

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

### 4.1 Measured, 2026-07-31 (H200)

`scripts/measure_kv_coefficients.sh` weighs per-process device memory rather than scraping a log
line that this llama.cpp build does not print. Two sweeps, because one cannot separate the terms:

**Phase 1 — sweep `-c` at `-np 1`.** Linear from 16384 up, residual **zero** at all three points:

```
used(c) = 15414067200 + 13440·c        c = 4096 / 8192 sit 25.5 / 9.0 MiB above the line
```

**Phase 2 — hold `-c 65536`, sweep `-np 1/2/4/8`.** The line is *not* flat, so the two-term model
is the right shape for this engine:

```
C_seq = 125829120  (120.000 MiB/sequence, from np 4→8)
floor = 626052064  identical to the byte at BOTH np=4 and np=8
```

Three independent routes agree. The sweeps reconcile exactly — `floor(np=1) 670092256 + C_seq =
795921376`, byte-identical to the phase-1 intercept measured on a different run. And the GGUF
geometry predicts the sliding windows at 25 layers × 8 kv heads × 256 × 1.625 over a 1536-token
window = 121.88 MiB against the 120.00 measured.

**What this replaced, and why nothing caught it.** The solved anchors were wrong in *shape*: `g`
62 % high, `C` 8 % low, and no process floor at all. The net error therefore **flips sign with
session mix** — the worst failure shape for a number nobody re-derives:

| shape | solved | real | |
|---|---|---|---|
| 4 × 32768 (the manifest's own) | 3.316 GB | 2.891 GB | +0.43 over |
| 1 × 131072 | 2.968 GB | 2.513 GB | +0.46 over |
| 20 × 2048 | 3.211 GB | 3.693 GB | **−0.48 under** |

A single-shape spot-check shows one and hides the other. It also corrects the capacity arithmetic
in `config/base.toml`: a 60 GB KV pool buys **~105** concurrent 32k sessions, not the ~72 stated.

**The process floor has no manifest field, deliberately.** It is once per engine process; every
manifest field is per token or per sequence. `SPARK_ENGINE_RESERVE_BYTES` must absorb
≥ `670092256` **per resident model process**, and `activation_high_water_bytes` will not catch it
— that field is declared and read by nothing.

**The geometry was wrong in every field.** Read off the GGUF the same day: `block_count = 30`,
not 62; `head_count_kv` is a per-layer array `[8,8,8,8,8,2] × 5`; head dims are asymmetric, 512
global against 256 SWA. `ISWA` gained optional `local_n_kv_heads` / `local_head_dim` so the
manifest can state both classes. Note the server log cannot answer this — at verbosity 3 this
build prints no metadata block at all, so every `grep` for `n_head_kv` returns nothing and reads
as a broken command rather than an absent feature. Use
`uvx --from gguf gguf-dump --no-tensors --json --json-array <gguf>`.

**Still open.** The linear term does not reconcile with the corrected geometry: 5 global × 2 × 512
× 1.625 predicts **8320** B/token against **13440** measured. The old geometry predicted 16640, so
the measurement sits between two wrong answers and matches neither. There is an allocation in the
unified cache this arithmetic does not model — worth closing before anyone computes a coefficient
for the next model on paper instead of weighing it.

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

## 6. M7 — one image, both boxes

**Rewritten 2026-07-29.** [`engine/Dockerfile`](../../projects/spark/engine/Dockerfile) previously
targeted `nvcr.io/nvidia/l4t-cuda:12.2.2` — the **Jetson** line, wrong NVIDIA product family for a
server-class DGX Spark regardless of CUDA version, and CUDA 12.2 predates Blackwell besides. It also
never built or installed `llama-server` — only the Python `spark_engine` wrapper. A container built
from it could boot the budget authority and would have nothing to spawn. Confirmed by reading the
file; it had never been built, so nothing had contradicted it.

### 6.1 The design: one Dockerfile, multi-arch by construction

Both target boxes get the same file. `nvidia/cuda` ships a genuine multi-arch manifest (amd64 +
arm64/sbsa — not the Jetson L4T line), so `docker buildx build --platform linux/amd64,linux/arm64`
resolves the correct base per platform automatically. The only thing that must change between
builds is the compute capability to compile for, since that cannot be autodetected across two
different boxes:

```bash
# hcd-dept-h200  (x86_64, Hopper)
docker build -f engine/Dockerfile --build-arg SPARK_CUDA_SM=90  -t spark-engine:h200  .

# DGX Spark      (arm64, Blackwell / GB10)
docker build -f engine/Dockerfile --build-arg SPARK_CUDA_SM=121 -t spark-engine:spark .
```

`docker-compose.yml` wires this as `${SPARK_CUDA_SM:-90}`, so `docker compose build spark-engine`
on either box only needs that one environment variable set correctly.

Three stages: `llama-build` compiles `llama-server` from source with the flags §6.2 justifies;
`engine-build` installs the `spark_engine` Python package into a venv on the same base OS as the
runtime stage (Ubuntu 24.04 throughout, chosen specifically so the venv's compiled extensions —
`pydantic-core`, `cryptography` — never cross a glibc boundary); `runtime` copies the binary and the
venv into a minimal final image and runs as the same non-root `spark` user the control-plane image
already uses. `BUILD_CUDA_IMAGE_TAG` and `RUNTIME_CUDA_IMAGE_TAG` are deliberately separate `ARG`
names — a single reused name would mean any future `--build-arg CUDA_IMAGE_TAG=` override collapsed
the devel/runtime split.

### 6.2 The build flags, and why each one is there

```dockerfile
cmake -B build \
  -DGGML_CUDA=ON \
  -DGGML_NATIVE=OFF \
  -DCMAKE_CUDA_ARCHITECTURES=${SPARK_CUDA_SM} \
  -DGGML_CUDA_FA_ALL_QUANTS=ON
```

- **`GGML_CUDA_FA_ALL_QUANTS=ON` is not optional.** SHINRAI serves quantized KV in production
  (`-ctk q8_0 -ctv q4_0`), and llama.cpp only compiles the Flash-Attention × KV-quant kernel matrix
  this flag opts into — a default build carries matched pairs only (`q8_0`/`q8_0`, `f16`/`f16`).
  Without it, boot fails at **context creation**, not at model load, with
  `quantized V cache was requested, but this requires Flash Attention`. Found on `hcd-dept-h200`
  2026-07-29 running the naive build; see [the M0 spike](spark-m0-engine-selection.md), Step 4
  finding, for the full diagnosis and the discriminating test that isolated it. The fix was rebuilt
  and confirmed the same day: `llama-server` links cleanly against `ggml` commit `e3546c7`
  (version `0.16.0`) with this flag set, CUDA toolkit 12.6.85, GCC 13.4.0 — that is now the
  known-good reference build recorded in the Dockerfile.
- **`GGML_NATIVE=OFF`** — the build must target `SPARK_CUDA_SM` explicitly, never the build host's
  own detected architecture. The two are frequently different boxes, by design.
- **`LLAMA_CPP_REF` is pinned, not `master`.** A moving ref here means the image nobody can
  reproduce. Bump it deliberately when there's a reason to.

### 6.3 Built and boot-verified on the H200 (2026-07-30)

**Status: the image builds, and the engine boots inside it.** Getting there took five distinct
defects, and the pattern across them is the point worth keeping: **every one was invisible to
every static gate.** 736 tests passed, `mypy` was clean, `ruff` was clean, and the image was
still unbuildable or unrunnable at each step. They were found only by building and executing.

| # | Defect | Found by |
|---|---|---|
| 1 | `libcuda.so.1` absent — the CUDA **driver** is not in any `nvidia/cuda` image | the link failing at 100 % |
| 2 | `-L` cannot resolve an **indirect** dependency; `-rpath-link` is the required flag | the same link failing again after the first fix |
| 3 | The engine is a uv **workspace member**; copying its manifest alone cannot resolve `workspace = true` | `uv sync` refusing |
| 4 | `ARG` used in a `FROM` must be declared **before the first `FROM`** | `FROM nvcr.io/nvidia/cuda:` → `invalid reference format`, after both earlier stages had built |
| 5 | Only the executable was copied out; this llama.cpp links as **shared libraries** | running the binary |
| 6 | `nvidia-ml-py` lives in the `gpu` **extra** — without it the probe cannot import a binding on *any* host | booting the container |
| 7 | `libgomp1` (OpenMP, used by ggml for CPU threading) is in `-devel` but not `-runtime` | running the binary again |

Defect 6 is the instructive one. The container refused to start with a `DeviceProbeError` and a
non-zero exit — *exactly* the fail-closed behaviour the design demands — but the cause was
`ModuleNotFoundError: No module named 'pynvml'`. It would have refused identically on a healthy
GPU host, and the message would have read as "no GPU" rather than "no binding installed".

**The image now self-verifies three things at build time**, because each corresponds to a defect
above that a passing test suite could never have caught: the Python imports resolve
(`spark_engine` + the four `spark.*` subpackages the import contract permits), the NVML binding
is present, and `ldd` reports no unresolved libraries for `llama-server`.

`libcuda.so.1` is deliberately **excluded** from that last assertion. It is the one library that
*should* be missing at build time, and an assertion demanding it would push someone toward
"fixing" it by shipping the stub — which would shadow the injected driver and make every CUDA
call a silent no-op. A container that looks healthy and computes nothing is worse than one that
fails loudly.

**Verified end state on the H200:**

```text
$ … --entrypoint /opt/llama.cpp/bin/llama-server … --version
libcuda.so.1: cannot open shared object file      ← correct: driver injected at runtime only

$ … -e SPARK_ENGINE_ADDRESS=… spark-engine:h200   ← no device, no override
DeviceProbeError: nvmlInit failed: NVML Shared Library Not Found   exit=1
  ← fail-closed for the RIGHT reason: binding present, nvmlInit reached, device absent

$ … -e SPARK_ENGINE_DEVICE='{…}' spark-engine:h200
budget_started total=150101557248 kv_pool=80454434684 reserve=8105484091 max_leases=4096
  ← boots, sizes the budget from the MEASURED device, serves its socket
```

**Still unproven:** `llama-server` has never executed with a driver present, and no model has been
loaded. That needs GPU access inside a container, which rootless `podman` on this cluster does not
provide — so it waits for either CDI device injection or the DGX Spark. The Q3 measurement does
**not** wait on it: the native llama.cpp build on that box serves for that.

**An inconsistency this surfaced.** The engine sized `reserve=8.1 GB` / `kv_pool=80.5 GB` from
`_RESERVE_FRACTION = 0.054` and `_KV_FRACTION = 0.536` in `spark_engine/bootstrap.py` — fractions
whose docstrings read *"6 GB of a 112 GB device"*. Applied to this 150 GB device they scale to
figures that **disagree with the H200 override block documented in `config/base.toml`** (6 GB /
90 GB). The engine is the budget authority by design, so its numbers are the ones that govern;
the config block describes something that does not. Reconcile the two in M5b, when the measured
coefficients replace the provisional fractions.

### 6.3.1 The original finding, for the record

Building it the first time produced one failure, the classic containerised-CUDA trap:

```text
ld: warning: libcuda.so.1, needed by ../../bin/libggml-cuda.so.0.17.0, not found
ld: libggml-cuda.so.0.17.0: undefined reference to `cuMemCreate'
ld: libggml-cuda.so.0.17.0: undefined reference to `cuMemAddressReserve'   … and 9 more
```

**`libcuda.so.1` is the NVIDIA *driver*, not the CUDA toolkit.** No `nvidia/cuda` image ships it;
the container toolkit injects the host's copy at **runtime**. Every object compiled — the failure
was at 100 %, on the final link of `llama-server` only. Fixed by pointing the link-time search path
at the stub the `-devel` image provides for this purpose (`LIBRARY_PATH`, plus a `.so.1` symlink so
`ld` finds the SONAME it is looking for).

The distinction that matters and is easy to get wrong: **`LIBRARY_PATH` (link time), never
`LD_LIBRARY_PATH` (run time)** — aiming the runtime loader at a stub would shadow the real driver,
and every CUDA call would then execute against a library whose functions do nothing. The stub never
leaves the build stage.

**It also proved `LLAMA_CPP_REF` is not the verified build.** The container produced
`libggml-cuda.so.`**`0.17.0`**, while the native H200 build reported ggml **0.16.0** (commit
`e3546c7`). So `afeebe1` resolves to something newer than what was actually tested — confirming the
second caveat recorded against that ARG. Replace it with the full SHA from the native checkout
(`git -C ~/ansh/llama.cpp rev-parse HEAD`) before this image is treated as reproducing anything.

On the encouraging side, the build compiled `gemma4a`, `gemma4v`, `gemma4ua` and `gemma4uv` under
`tools/mtmd` — this llama.cpp carries Gemma 4 multimodal support, which is what the product's
`mmproj` path needs.

### 6.4 What is still open, honestly

- **`BUILD_CUDA_IMAGE_TAG` defaults to `12.8.1-devel-ubuntu24.04`, unconfirmed on the target.**
  Blackwell/`sm_121` support requires a CUDA toolkit new enough to know the architecture exists.
  This has been verified only at `sm_90` on the H200. Confirm the tag against the DGX Spark's
  installed driver before trusting it there — an M0-b observation.
- **The bundled web UI fetches from `huggingface.co` at configure time** (`Provisioning UI assets`
  in the build log) — network egress during an image build for a product that otherwise runs
  zero-egress on-prem. The exact CMake option to disable it was not confirmed against the pinned
  ref before this design was written (llama.cpp is not vendored in this repository); check upstream
  `CMakeLists.txt` for it, or vendor the dist tarball and point the build at a local mirror, before
  this image ships to a client site. Not a blocker for M0/M4 verification — a blocker for release.
- ~~**`engine/` has no dedicated `uv.lock`** — confirm `nvidia-ml-py` resolves on arm64.~~
  **CLOSED 2026-07-30, with evidence.** `engine/` is a workspace member and the root `uv.lock`
  covers it. Auditing every locked distribution: 36 are universal (`py3-none-any`) and 8 ship
  aarch64 wheels (`ast-serialize`, `cffi`, `cryptography`, `grimp`, `librt`, `pydantic-core`,
  `pyyaml`, `ruff`) — **nothing is left unresolvable on arm64**. `nvidia-ml-py` in particular is
  `nvidia_ml_py-13.610.43-py3-none-any.whl`, pure Python, so the concern that prompted this item
  does not arise: it needs no arch-specific wheel at all. No re-lock required.
- **The x86 image is buildable and runnable on the H200 today** — `gpurun -g N --docker` blocks
  `-p`/`--network host`, but the engine never needed a TCP port: `docker-compose.yml` already
  connects `spark-api` and `spark-engine` over a shared UDS on a tmpfs volume, which survives that
  restriction untouched. **The arm64 image still builds and boots only on the DGX Spark itself** —
  cross-compiling a CUDA C++ target under QEMU emulation is not worth attempting; build natively on
  each box and combine into one manifest with `docker buildx imagetools create` if a single
  multi-arch tag is wanted downstream.

**Do not attempt the arm64 build on the dev machine or the H200, and do not report one as done.**
The x86 image, however, can and should be built and boot-verified on the H200 now — that closes the
one part of M7 this box can actually prove.

### 6.5 Who owns the engine process — the contradiction §15.4 shipped with

The Phase 2 design says, in one paragraph, both that *"the supervisor spawns it, watches it, and
restarts it"* and that *"in compose terms both containers exist"*. Those cannot both hold.
`asyncio.create_subprocess_exec` starts a child in the **caller's own container**, so a peer
container is not something a supervisor can spawn, watch, or SIGTERM. The compose file was written
to one half of that sentence and the supervisor to the other, and because the image had never been
built, nothing forced the two to meet.

Resolved by making the choice explicit rather than picking a winner — both topologies are
legitimate and want different things:

| | `EngineLaunch.SPAWN` (default) | `EngineLaunch.ATTACH` |
|---|---|---|
| Who starts the engine | The supervisor, as a child process | The orchestrator, as a peer container |
| Who restarts it after a crash | The supervisor, with bounded back-off (M8) | Docker (`restart: unless-stopped`) |
| The socket address | Assigned by the supervisor, passed to the child | **Agreed configuration** — both sides must name the same path on the same shared tmpfs |
| Correct for | One container holding both processes; every local run | The production two-container split, where only the engine has the GPU |
| Cost | The API image must carry CUDA + the engine | No supervisor-owned restart; peer death is noticed when a call fails, not when a process exits |

Under ATTACH the supervisor also **must not** unlink the socket on shutdown (it belongs to a
still-running peer — removing it would leave a live engine unreachable to every later connect) and
must not pretend to restart what it cannot start. Both are implemented; `restart()` fails closed
with `attach_mode_cannot_restart_peer` and stays `LOST`, which is honest, and admission is already
refusing by then.

`uds_path` defaults to `/tmp/spark-engine.sock`, which is **private per container** — the
two-service topology has to point it at the shared mount, and compose now does
(`/var/run/spark/engine.sock`).

**This is a design-document correction, not just an implementation detail.** §15.4 of
[the Phase 2 design](spark-runtime-phase2.md) should be amended to say which topology it means.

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
| **M0-a** | Engine selection — artifact, serving, KV, quality | — | — | ✅ **DONE — llama.cpp**, Q3 measured 2026-07-31 (§4.1) | re-confirm |
| **M0-b** | Platform — arm64 `sm_121`, TFLOPS, allocatable, swap | hardware | — | ❌ cannot | ✅ **required** |
| **M4** | First real runner + Gemma 4 manifest | M0-a | ✅ built, wired, 19/19 conformance | ✅ **COMPLETE — 26B-A4B loads and generates** | re-run conformance |
| **M5b** | Measured KV coefficients | M4 | dev machine | ✅ **`g` and `C` MEASURED** (§4.1) · ledger-vs-`nvidia-smi` gate written, ⚠️ never run | re-confirm |
| **M6-real** | KV freed within one decode step | M5b | dev machine | ✅ **PASSED on hardware** | re-confirm |
| **M7** | arm64 CUDA image | M0-b, M4 | ✅ **written** | ⚠️ x86 image **builds** as of 2026-07-30 (§6.3); boot unverified | ✅ arm64 builds and boots only there |
| **M9-real** | The exit gate | M6-real, M7 | dev machine | ⚠️ rehearsal | ✅ **the gate** |

**The critical path is now hardware.** M4 is built and wired and M5b's sweep is done; every
remaining item is an execution step on a device rather than something to write. The shortest path
to closing Phase 2 is now: **run `pytest -m gpu` under `gpurun`** — which exercises the new
ledger-versus-device gate against the measured manifest — then mark the exit gate `gpu` and run
it, then the DGX Spark for M0-b and M7.

⚠️ **The container path is blocked on an admin, not on code.** `podman` 4.9.3 on `hcd-dept-h200`
hardcodes its CDI search to `/etc/cdi` and `/var/run/cdi`, both root-owned, and the working
account is not in sudoers — so a generated-and-valid spec at `~/.cdi/nvidia.yaml` still ends at
`unresolvable CDI devices`. Installing `/etc/cdi/nvidia.yaml` is a request, not a workaround, and
`docker-compose.yml` needs it too: its `deploy.resources.reservations.devices` block is
docker/swarm syntax `podman-compose` does not honour. The gates above run natively and are
unaffected. Full diagnosis in `projects/spark/engine/Dockerfile`.

---

## 9. What must not regress

- **815 existing tests pass. `mypy` clean on all 173 files, `ruff check` 0, `ruff format` clean,
  10/10 import-linter contracts** — verified on **both** Windows and the Linux H200. These are a
  floor, not a baseline to erode; the audit that produced them is recorded in §1.1. Note that
  `mypy` clean is only platform-independent because of the `unused-ignore` codes in
  `bootstrap/channel.py` — the UNIX-socket calls there exist on Linux and not on Windows, so a
  suppression needed on one is flagged as redundant on the other.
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

## 10. The hardware runbook

Everything below runs on `hcd-dept-h200` unless marked otherwise. Ordered so each step's output
is the next step's input, and so the cheap checks fail before the expensive ones start.

### Step 0 — confirm the tree is what you think it is

```bash
cd ~/ansh/shinrai/shinrai_new/projects/spark
git pull && uv sync --locked
uv run pytest -q            # expect: 815 passed, 7 deselected
uv run mypy && uv run ruff check . && uv run lint-imports
```

If the count is not 815 the pull is incomplete, and every result after this is about a different
codebase. **Do not skip this** — an earlier session spent three rebuilds diagnosing a stale
checkout that looked exactly like a code defect.

!!! danger "`uv sync --locked` uninstalls the GPU extra. Re-add it before any `-m gpu` run."
    The `gpu` extra lives on the **engine** package, so a plain workspace sync removes
    `nvidia-ml-py` and the device probe then fails with
    `no usable NVML binding (ModuleNotFoundError: No module named 'pynvml')` — which reads
    exactly like a broken GPU and is nothing of the kind.

    ```bash
    uv sync --package spark-engine --extra gpu
    ```

    Run this **after** every `uv sync --locked` and **before** every `-m gpu` invocation. The
    first version of this runbook omitted it and cost a run; the probe's error message names
    the fix, which is the only reason it was a minute rather than an afternoon.

### Step 1 — settle the llama.cpp pin (30 seconds, and it gates the Q3 numbers)

```bash
git -C ~/ansh/llama.cpp rev-parse HEAD
podman run --rm --entrypoint cat spark-engine:h200 /opt/llama.cpp/commit
```

If they differ, decide which commit is the reference — **the one whose FA/KV behaviour was
actually measured** — and set `LLAMA_CPP_REF` to it. The Q3 coefficients and the quantized-KV
kernel matrix are both properties of the build, so recording measurements against an ambiguous
pin makes them unattributable.

### Step 2 — stage the weights and read the artefact's real numbers

```bash
ls -l  <gguf>                                    # weight_bytes
sha256sum <gguf>                                 # the artefact identity M0 §7 still lacks
```

The manifest's `[ARCH]`-tagged fields are marked ⚠ because they came from this project's solved
anchors, not from the artefact. `weight_bytes` is reconciled at 5 % tolerance: too low
quarantines a healthy model, too high withholds memory nothing uses.

### Step 3 — the gates that close M4, M6-real and M9's accounting clause

```bash
uv sync --package spark-engine --extra gpu     # ← the extra, again; see Step 0
SPARKGATE_MODEL_GGUF=$HOME/ansh/models/<real-file>.gguf gpurun uv run pytest -m gpu -v
```

**Use a path that exists.** `<real-file>` is a placeholder; pasting it literally produces
`SPARKGATE_MODEL_GGUF=… does not exist` and four skips. That message is deliberate — it
distinguishes a wrong path from an unset variable — but a skipped gate proves nothing, so check
the summary line says `passed`, not `skipped`.

Four of the seven `gpu` tests need the weights. **Read the skip reasons**: they distinguish "no
variable" from "that file does not exist", because a gate that skips silently reads as a gate
that passed.

What each proves, and what to do when it fails:

| Test | Proves | If it fails |
|---|---|---|
| `a_real_model_loads_and_measures_its_own_weights` | spawn → readiness → measurement | Most likely the readiness poll. llama.cpp answers `/health` with **200 while still mapping weights**; `is_ready()` exists for exactly that, so a failure here is either a slower path than the 10-minute ceiling or a different health shape |
| `the_output_depends_on_the_input` | **a real model is behind the ABI** | Identical output for two prompts means a placeholder is still wired in |
| `a_cancelled_generation_frees_its_kv_within_a_decode_step` | M6-real | KV still held after release means the transport stream was not closed — check `_execute`'s `finally` |
| `repeated_generations_leave_nothing_outstanding` | M9 accounting | A non-zero count is a leak, and it is real: nothing here advances a clock |

### Step 4 — M5b, the measurement that replaces a derivation

```bash
gpurun -g 1 bash -lc '
M=<gguf>; B=$HOME/ansh/llama.cpp/build/bin/llama-server
for c in 8192 32768 65536; do for np in 1 2 4; do
  echo "=== c=$c np=$np ==="
  timeout 90 $B -m $M -ngl 999 -fa on -ctk q8_0 -ctv q4_0 -c $c -np $np     --host 127.0.0.1 --port 8003 2>&1 | grep -iE "KV (self|buffer|cache)|n_ctx "
done; done'
```

Fit `kv_bytes(n_seq, n_tokens) = n_seq × (g × n_tokens + C)` from the reported sizes. **Measure
the model you will actually serve** — the figures recorded so far are E4B's, and per-model
coefficients do not transfer to the 26B-A4B.

Then carry `g` and `C` into `models/<model>/model.yaml`, **not** into `kv_cost.py`: the design is
explicit that the coefficients are manifest fields, and the anchors stay what they are — test
fixtures and sizing arithmetic.

While the sweep is running, close the three M0 fields still marked NOT CAPTURED:

```bash
nvidia-smi --query-gpu=driver_version,memory.total --format=csv
swapon --show          # must be empty: privacy invariant B9
```

### Step 5 — reconcile the two budgets

With `g` and `C` measured, the engine's provisional fractions can be replaced by stated bytes:

```bash
SPARK_ENGINE_RESERVE_BYTES=…  SPARK_ENGINE_KV_POOL_BYTES=…
```

Both or neither — stating one is refused. Confirm with the `engine_budget_resolved` log line,
which names `pool_source` so the fallback is never invisible.

### What still cannot be done on this box

| Item | Why |
|---|---|
| The engine container with a real driver | rootless `podman` gives a container no device; needs CDI injection or the Spark |
| The arm64 image | Cross-compiling a CUDA target under emulation is not worth attempting; build natively on the Spark |
| **M0-b** — `sm_121`, prefill TFLOPS, allocatable-vs-nominal, unified-memory coherence | Platform properties of a machine this is not |
| The **release** blocker: the image build fetches a UI bundle from `huggingface.co` at configure time | Network egress during a build for a zero-egress product. Fine for verification, not for a client site |

---

## Related

- [M0 — engine selection spike](spark-m0-engine-selection.md) — the blocker
- [Phase 2 design](spark-runtime-phase2.md) — Part I §1–28, Part II M0–M9
- [Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md) — read with §1 above in hand
- [Agent brief](spark-phase2-completion-agent-brief.md) — the executable prompt for this document
